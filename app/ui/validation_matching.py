"""Local validation runtime used by the PySide6 prototype UI.

The prototype uses the same unified SQLite repository as the rest of the
application. On first launch it migrates the old local validation archive (if
present) or seeds the bundled/demo manifest into ``found_items``. Workbench
code still receives :class:`FoundItem` objects with absolute image paths for
display and model preprocessing; the database itself only stores relative
paths.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from app.ai.candidate_filter import CandidateFilter
from app.ai.feature_cache import FeatureCache
from app.ai.feature_extractor import ImageFeatureExtractor, TextFeatureExtractor
from app.ai.image_processor import ImageProcessor
from app.ai.matching_explainer import MatchingExplainer
from app.ai.modality_fusion import ModalityFusionModel
from app.ai.model_manager import ChineseClipModelManager
from app.ai.ranking import CandidateRanker
from app.core.config import AppConfig, load_config
from app.core.exceptions import ValidationError
from app.core.paths import (
    DEFAULT_WORKSPACE_CLIP_WEIGHTS,
    PROJECT_ROOT,
    iter_model_weight_files,
)
from app.core.validators import validate_description, validate_optional_text
from app.models.found_item import FoundItem
from app.models.matching import MatchResult
from app.models.user import User
from app.services.auth_service import AuthService
from app.services.claim_service import ClaimService
from app.services.found_item_service import FoundItemService
from app.services.lost_item_service import LostItemService
from app.services.matching_service import MatchingService
from app.services.notification_service import NotificationService
from app.services.permission_service import Action, PermissionService
from app.storage.database import Database
from app.storage.db_initializer import initialize_database
from app.storage.file_storage import ImageStorage
from app.storage.local_validation_store import LocalFoundRecord
from app.storage.repositories.claim_repository import ClaimRepository
from app.storage.repositories.found_repository import FoundItemRepository
from app.storage.repositories.log_repository import LogRepository
from app.storage.repositories.lost_repository import LostItemRepository
from app.storage.repositories.matching_repository import MatchingResultRepository
from app.storage.repositories.notification_repository import NotificationRepository
from app.storage.repositories.user_repository import UserRepository
from app.storage.validation_archive import (
    ARCHIVE_USERNAME,
    DEMO_FINDER_USERNAME,
    VALIDATION_USERNAME,
    ensure_archive_user,
    ensure_demo_finder_user,
    ensure_validation_user,
    migrate_local_validation_store,
    seed_found_items_from_manifest,
)
from app.utils.time_utils import utc_now

WORKSPACE_ROOT = PROJECT_ROOT.parent
DEFAULT_MANIFEST = PROJECT_ROOT / "data" / "local_validation" / "collected_items.json"
DEMO_MANIFEST = PROJECT_ROOT / "tests" / "fixtures" / "collected_40" / "manifest.json"
DEFAULT_FUSION_MODEL = PROJECT_ROOT / "data" / "models" / "modality_fusion.json"
DEFAULT_LOCAL_WEIGHTS = DEFAULT_WORKSPACE_CLIP_WEIGHTS
DEMO_QUERY_TIME = "2026-11-26T14:00:00+08:00"
DEMO_PLACE_ID = "way/399008979"
# Kept for backward compatibility with legacy local archive records.
UNKNOWN_FINDER = 2**63


def _bundled_manifest() -> dict[str, Any]:
    photos = PROJECT_ROOT / "tests" / "fixtures" / "matching"
    return {
        "items": [
            {
                "id": f"样本 {number:02d}",
                "record_id": number,
                "source_note": title,
                "found_text": description,
                "found_at": found_at,
                "found_location": location,
                "found_image_path": str(photos / photo),
            }
            for number, (title, description, photo, found_at, location) in enumerate(
                (
                    (
                        "银色保温瓶",
                        "银色不锈钢保温瓶，配黑色杯盖",
                        "thermos.jpg",
                        "2026-11-26T14:30:00+08:00",
                        "西土城路校区教一楼",
                    ),
                    (
                        "黑色雨伞",
                        "黑色长柄雨伞",
                        "umbrella.jpg",
                        "2026-11-27T15:00:00+08:00",
                        "沙河校区公共教学楼",
                    ),
                    (
                        "练习本",
                        "一叠学生练习本",
                        "exercise_books.jpg",
                        "2026-11-26T17:10:00+08:00",
                        "西土城路校区南区教学楼",
                    ),
                ),
                start=1,
            )
        ],
    }


def resolve_workspace_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path.resolve()
    project_path = (PROJECT_ROOT / path).resolve()
    if project_path.is_file():
        return project_path
    return (WORKSPACE_ROOT / path).resolve()


def is_complete_seed_manifest(path: Path | None) -> bool:
    """Return whether a manifest contains the complete 40-record starter set."""
    if path is None or not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list) or len(items) != 40:
            return False
        identifiers = [str(item.get("id", "")).strip() for item in items if isinstance(item, dict)]
        if (
            len(identifiers) != 40
            or len(set(identifiers)) != 40
            or any(not value for value in identifiers)
        ):
            return False
        return all(
            isinstance(item, dict)
            and bool(str(item.get("source_note", "")).strip())
            and bool(str(item.get("found_text", "")).strip())
            and Path(resolve_workspace_path(str(item.get("found_image_path", "")))).is_file()
            for item in items
        )
    except (OSError, TypeError, ValueError):
        return False


def available_seed_manifest() -> Path | None:
    """Choose the tracked starter set, falling back to the prepared local copy."""
    for candidate in (DEMO_MANIFEST, DEFAULT_MANIFEST):
        if is_complete_seed_manifest(candidate):
            return candidate
    return None


def _resolve_image_paths(
    image_storage: ImageStorage,
    paths: tuple[str, ...],
) -> tuple[str, ...]:
    """把数据库相对路径解析为模型/界面可读取的绝对路径。"""
    resolved: list[str] = []
    for raw in paths:
        path = Path(raw)
        resolved.append(str(path if path.is_absolute() else image_storage.absolute_path(path)))
    return tuple(resolved)


class _ResolvedFoundRepository:
    """Adapter: repository returns DB-relative paths, matching needs absolute paths."""

    def __init__(self, repository: FoundItemRepository, image_storage: ImageStorage) -> None:
        self._repository = repository
        self._image_storage = image_storage

    def _resolve(self, item: FoundItem) -> FoundItem:
        return replace(
            item,
            image_paths=_resolve_image_paths(self._image_storage, item.image_paths),
        )

    def list_open_candidates(self, *, category=None, since=None, limit=200):
        return [
            self._resolve(item)
            for item in self._repository.list_open_candidates(
                category=category,
                since=since,
                limit=limit,
            )
        ]

    def get_by_id(self, item_id: int) -> FoundItem | None:
        item = self._repository.get_by_id(item_id)
        return None if item is None else self._resolve(item)


class _ResolvedLostRepository:
    """Adapter that resolves a stored query's relative image paths for AI use."""

    def __init__(self, repository: LostItemRepository, image_storage: ImageStorage) -> None:
        self._repository = repository
        self._image_storage = image_storage

    def get_by_id(self, item_id: int):
        item = self._repository.get_by_id(item_id)
        if item is None:
            return None
        return replace(
            item,
            image_paths=_resolve_image_paths(self._image_storage, item.image_paths),
        )


class _UnifiedArchiveStore:
    """Compatibility view over the unified repository for the prototype UI."""

    def __init__(self, repository: FoundItemRepository, image_storage: ImageStorage) -> None:
        self._repository = repository
        self._image_storage = image_storage

    def list_records(self) -> list[LocalFoundRecord]:
        records: list[LocalFoundRecord] = []
        for item in self._repository.list_all(limit=1000):
            if item.id is None:
                continue
            paths = _resolve_image_paths(self._image_storage, item.image_paths)
            records.append(
                LocalFoundRecord(
                    id=int(item.id),
                    display_id=item.display_id or f"OBJ{int(item.id):03d}",
                    title=item.title,
                    description=item.raw_description,
                    image_path=Path(paths[0]) if paths else self._image_storage.images_dir,
                    found_at=item.found_at or utc_now(),
                    location=item.location or "",
                    finder_id=item.finder_id,
                )
            )
        return records


class ValidationMatchingRuntime:
    """Connect prepared collection items to the real matching service."""

    def __init__(
        self,
        *,
        config: AppConfig | None = None,
        manifest_path: Path | None = DEFAULT_MANIFEST,
        fusion_model_path: Path = DEFAULT_FUSION_MODEL,
        bundled_samples: bool = False,
        auth: AuthService | None = None,
        demo: bool = False,
    ) -> None:
        self.auth = auth
        self.demo = demo
        self.bundled_samples = bundled_samples
        self.manifest_path = (
            None
            if bundled_samples or manifest_path is None
            else manifest_path.expanduser().resolve()
        )
        if bundled_samples:
            self.manifest = _bundled_manifest()
        elif is_complete_seed_manifest(self.manifest_path):
            self.manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        else:
            self.manifest = {"items": []}

        self.config = config or load_config()
        if (
            not iter_model_weight_files(self.config.resolved_model_dir(PROJECT_ROOT))
            and DEFAULT_LOCAL_WEIGHTS.is_file()
        ):
            self.config = replace(
                self.config,
                ai=replace(self.config.ai, model_dir=str(DEFAULT_LOCAL_WEIGHTS.parent)),
            )
        self.paths = self.config.resolved_paths(PROJECT_ROOT)
        self.paths.ensure_directories()

        # Unified database + repositories.
        self.database = Database(self.paths.database_file)
        initialize_database(self.database)
        self.users = UserRepository(self.database)
        self.found_repository = FoundItemRepository(self.database)
        self.lost_repository = LostItemRepository(self.database)
        self.claim_repository = ClaimRepository(self.database)
        self.matching_repository = MatchingResultRepository(
            self.database,
            model_name=self.config.ai.model_name,
            candidate_limit=5,
        )
        self.logs = LogRepository(self.database)
        self.notification_repository = NotificationRepository(self.database)
        self.notifications = NotificationService(
            self.notification_repository,
            permissions=PermissionService(),
        )
        self.image_storage = ImageStorage(
            self.paths.images_dir,
            allowed_formats=self.config.ai.allowed_image_formats,
            max_size_mb=self.config.ai.max_image_size_mb,
        )
        self.image_storage.ensure_layout()
        self.archive_user = ensure_archive_user(self.users)
        self.demo_finder_user = ensure_demo_finder_user(self.users) if demo else None
        self._validation_actor = ensure_validation_user(self.users)
        self.store = _UnifiedArchiveStore(self.found_repository, self.image_storage)

        self._seed_or_migrate_archive()

        self._resolved_repository = _ResolvedFoundRepository(
            self.found_repository,
            self.image_storage,
        )
        self.found_items = [
            self._resolve_found_item(item)
            for item in self.found_repository.list_all(limit=1000)
        ]
        self.items_by_id: dict[int, dict[str, Any]] = {}
        self.manifest = {"items": [self._manifest_item(item) for item in self.found_items]}
        for item in self.found_items:
            if item.id is not None:
                self.items_by_id[int(item.id)] = self._manifest_item(item)

        self.model_manager = ChineseClipModelManager(self.config.ai, self.paths)
        cache_name = "bundled_samples" if bundled_samples else "local_validation"
        self.image_extractor = ImageFeatureExtractor(
            self.model_manager,
            ImageProcessor(
                allowed_formats=self.config.ai.allowed_image_formats,
                max_size_mb=self.config.ai.max_image_size_mb,
            ),
            FeatureCache(
                self.paths.features_dir / cache_name,
                model_name=self.config.ai.model_name,
            )
            if self.config.ai.feature_cache_enabled
            else None,
        )
        self.text_extractor = TextFeatureExtractor(self.model_manager)
        self.fusion_model_path = fusion_model_path.expanduser().resolve()
        self.fusion_model = (
            ModalityFusionModel.from_json(self.fusion_model_path)
            if self.fusion_model_path.is_file()
            else None
        )

        matching_config = replace(
            self.config.matching,
            candidate_limit=max(200, self.config.matching.candidate_limit, len(self.found_items)),
        )
        self.service = MatchingService(
            permissions=PermissionService(),
            lost_items=_ResolvedLostRepository(self.lost_repository, self.image_storage),
            found_items=self._resolved_repository,
            results=self.matching_repository,
            candidate_filter=CandidateFilter(matching_config),
            image_extractor=self.image_extractor,
            text_extractor=self.text_extractor,
            ranker=CandidateRanker(
                self.config.matching.weights,
                low_confidence_threshold=self.config.matching.low_confidence_threshold,
                modality_fusion_model=self.fusion_model,
            ),
            explainer=MatchingExplainer(self.config.matching),
            matching_config=matching_config,
        )
        self._found_service = FoundItemService(
            self.found_repository,
            self.image_storage,
            permissions=PermissionService(),
            logs=self.logs,
        )
        self.lost_items = LostItemService(
            self.lost_repository,
            self.image_storage,
            permissions=PermissionService(),
            logs=self.logs,
        )
        self.claims = ClaimService(
            self.claim_repository,
            self.lost_repository,
            self.found_repository,
            users=self.users,
            permissions=PermissionService(),
            database=self.database,
            logs=self.logs,
            notifications=self.notification_repository,
        )

    def _seed_or_migrate_archive(self) -> None:
        """Import missing starter rows without replacing persistent user records."""
        legacy_dir = self.paths.data_dir / "local_validation"
        migrate_local_validation_store(
            legacy_dir / "prototype_found_items.db",
            legacy_dir / "images",
            found_repository=self.found_repository,
            image_storage=self.image_storage,
            users=self.users,
            archive_user_id=int(self.archive_user.id),
        )
        seed_owner_id = self._sample_finder_id()
        seed_items = [
            {
                **item,
                "found_image_path": str(resolve_workspace_path(item["found_image_path"])),
            }
            for item in self.manifest["items"]
        ]
        # Three tiny bundled records only support isolated UI exercises. When an
        # existing archive was migrated, keep its contents instead of appending
        # these examples. The tracked 40-item manifest remains safely upserted.
        if self.bundled_samples and self.found_repository.count() > 0:
            return
        seed_found_items_from_manifest(
            seed_items,
            found_repository=self.found_repository,
            image_storage=self.image_storage,
            finder_user_id=seed_owner_id,
        )
        if not self.demo and seed_owner_id != self.archive_user.id:
            self.found_repository.reassign_finder(
                [str(item["id"]) for item in seed_items if item.get("id")],
                expected_finder_id=int(self.archive_user.id),
                new_finder_id=seed_owner_id,
            )

    def _sample_finder_id(self) -> int:
        """Give tracked sample records a real handler in normal account mode."""
        if self.demo_finder_user is not None and self.demo_finder_user.id is not None:
            return int(self.demo_finder_user.id)

        users = self.users.list_all(
            limit=500,
            exclude_usernames=(
                ARCHIVE_USERNAME,
                VALIDATION_USERNAME,
                DEMO_FINDER_USERNAME,
            ),
        )
        active_users = [user for user in users if user.is_active and user.id is not None]
        regular_users = [user for user in active_users if not user.is_admin()]
        owner = (regular_users or active_users)
        if owner:
            return int(owner[0].id)
        return int(self.archive_user.id)

    def _resolve_found_item(self, item: FoundItem) -> FoundItem:
        return replace(
            item,
            image_paths=_resolve_image_paths(self.image_storage, item.image_paths),
        )

    @staticmethod
    def _manifest_item(item: FoundItem) -> dict[str, Any]:
        display_id = item.display_id or f"OBJ{int(item.id or 0):03d}"
        return {
            "id": display_id,
            "record_id": item.id,
            "finder_id": item.finder_id,
            "status": item.status.value,
            "source_note": item.title,
            "found_text": item.raw_description,
            "found_at": item.found_at.isoformat() if item.found_at else "",
            "found_location": item.location or "",
            "found_image_path": item.image_paths[0] if item.image_paths else "",
        }

    def _register_found_item(self, item: FoundItem) -> None:
        self.found_items.append(item)
        if item.id is not None:
            self.items_by_id[int(item.id)] = self._manifest_item(item)
            self.manifest.setdefault("items", []).append(self._manifest_item(item))

    @property
    def actor(self) -> User:
        # Only standalone validation scripts omit the desktop session.
        return self.auth.current_user() if self.auth else self._validation_actor

    def publish_found_item(
        self,
        *,
        title: str,
        description: str,
        image_path: str | Path,
        found_at: datetime,
        location: str,
    ) -> FoundItem:
        """Persist a found record in the unified repository and add it to the pool."""
        actor = self.actor
        PermissionService().require(actor, Action.PUBLISH_FOUND_ITEM)
        title = validate_description(title, field="物品名称", max_length=100)
        description = validate_description(description, field="物品描述")
        location = validate_optional_text(location, field="拾得地点")
        if not location:
            raise ValidationError("请选择拾得地点。")
        if found_at.tzinfo is None:
            raise ValidationError("拾得时间需要包含时区信息。")
        if actor.id is None:
            raise ValidationError("当前用户尚未保存到数据库")
        relative_image = self.image_storage.save_image(image_path, owner_id=int(actor.id))
        display_id = self._next_display_id()
        try:
            saved = self._found_service.publish(
                actor,
                title=title,
                raw_description=description,
                location=location,
                found_at=found_at,
                image_paths=(relative_image.as_posix(),),
                display_id=display_id,
            )
        except Exception:
            self.image_storage.delete_image(relative_image)
            raise
        resolved = self._resolve_found_item(saved)
        self._register_found_item(resolved)
        return resolved

    def _next_display_id(self) -> str:
        """Continue the human-readable OBJ sequence used by imported records."""
        largest = 0
        for item in self.found_repository.list_all(limit=1000):
            value = item.display_id or ""
            if value.startswith("OBJ") and value[3:].isdigit():
                largest = max(largest, int(value[3:]))
        sequence = largest + 1
        display_id = f"OBJ{sequence:03d}"
        while self.found_repository.get_by_display_id(display_id) is not None:
            sequence += 1
            display_id = f"OBJ{sequence:03d}"
        return display_id

    @property
    def trained_ranker_loaded(self) -> bool:
        return self.fusion_model is not None

    @property
    def local_model_available(self) -> bool:
        return self.model_manager.is_available_on_disk()

    def run(
        self,
        *,
        raw_text: str,
        image_path: str | None,
        lost_at: datetime,
        location: str,
    ) -> MatchResult:
        raw_text = validate_description(raw_text, field="物品描述", allow_empty=True)
        location = validate_optional_text(location, field="遗失地点")
        if not raw_text and not image_path:
            raise ValidationError("请填写失主描述，或上传失主图片。")
        if not location:
            raise ValidationError("请选择失主遗失地点。")
        actor = self.actor
        if actor.id is None:
            raise ValidationError("当前用户尚未保存到数据库")
        relative_image = (
            self.image_storage.save_image(image_path, owner_id=int(actor.id))
            if image_path
            else None
        )
        image_paths = (relative_image.as_posix(),) if relative_image else ()
        title = raw_text.strip()[:100] or "图片失物查询"
        try:
            lost_item = self.lost_items.publish(
                actor,
                title=title,
                raw_description=raw_text,
                location=location,
                lost_at=lost_at,
                image_paths=image_paths,
            )
        except Exception:
            if relative_image is not None:
                self.image_storage.delete_image(relative_image)
            raise
        return self.service.run_for_lost_item(actor, int(lost_item.id))

    def close_found_item(self, item_id: int) -> FoundItem:
        """Close a record without deleting its database row or image."""
        self._found_service.close(self.actor, item_id)
        stored = self.found_repository.get_by_id(item_id)
        if stored is None:
            raise ValidationError("关闭后的拾得记录不存在")
        resolved = self._resolve_found_item(stored)
        self.found_items = [resolved if item.id == item_id else item for item in self.found_items]
        self.items_by_id[item_id] = self._manifest_item(resolved)
        self.manifest["items"] = [self._manifest_item(item) for item in self.found_items]
        return resolved


__all__ = [
    "DEMO_MANIFEST",
    "DEFAULT_FUSION_MODEL",
    "DEFAULT_MANIFEST",
    "ValidationMatchingRuntime",
    "available_seed_manifest",
    "is_complete_seed_manifest",
    "resolve_workspace_path",
]
