"""Local validation runtime used by the PySide6 prototype UI."""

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
from app.models.matching import MatchQuery, MatchResult
from app.models.user import User
from app.services.auth_service import AuthService
from app.services.matching_service import MatchingService
from app.services.permission_service import Action, PermissionService
from app.storage.local_validation_store import LocalFoundRecord, LocalValidationStore

WORKSPACE_ROOT = PROJECT_ROOT.parent
DEFAULT_MANIFEST = PROJECT_ROOT / "data" / "local_validation" / "collected_items.json"
DEMO_MANIFEST = PROJECT_ROOT / "tests" / "fixtures" / "collected_40" / "manifest.json"
DEFAULT_FUSION_MODEL = PROJECT_ROOT / "data" / "models" / "modality_fusion.json"
DEFAULT_LOCAL_WEIGHTS = DEFAULT_WORKSPACE_CLIP_WEIGHTS
DEMO_QUERY_TIME = "2026-11-26T14:00:00+08:00"
DEMO_PLACE_ID = "way/399008979"
# Unknown publishers cannot collide with SQLite rowids.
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
                    ("银色保温瓶", "银色不锈钢保温瓶，配黑色杯盖", "thermos.jpg",
                     "2026-11-26T14:30:00+08:00", "西土城路校区教一楼"),
                    ("黑色雨伞", "黑色长柄雨伞", "umbrella.jpg",
                     "2026-11-27T15:00:00+08:00", "沙河校区公共教学楼"),
                    ("练习本", "一叠学生练习本", "exercise_books.jpg",
                     "2026-11-26T17:10:00+08:00", "西土城路校区南区教学楼"),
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


class _InMemoryFoundRepository:
    def __init__(self, records: list[FoundItem]) -> None:
        self._records = records

    def list_open_candidates(self, *, category=None, since=None, limit=200):
        del category, since
        return self._records[:limit]


class _UnusedLostRepository:
    def get_by_id(self, item_id: int):
        del item_id
        return None


class _UnusedResultRepository:
    def save_result(self, result: MatchResult) -> int:
        del result
        return 1


class ValidationMatchingRuntime:
    """Connect prepared collection items to the real matching service."""

    def __init__(
        self,
        *,
        config: AppConfig | None = None,
        manifest_path: Path = DEFAULT_MANIFEST,
        fusion_model_path: Path = DEFAULT_FUSION_MODEL,
        bundled_samples: bool = False,
        auth: AuthService | None = None,
        demo: bool = False,
    ) -> None:
        self.auth = auth
        self.bundled_samples = bundled_samples
        self.manifest_path = None if bundled_samples else manifest_path.expanduser().resolve()
        if bundled_samples:
            self.manifest = _bundled_manifest()
        elif self.manifest_path is not None and self.manifest_path.is_file():
            self.manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        else:
            raise FileNotFoundError(
                f"缺少本地验证数据：{self.manifest_path}\n"
                "先运行 scripts/prepare_collected_dataset.py。"
            )
        if not self.manifest.get("items"):
            raise ValueError(f"验证数据为空：{self.manifest_path}")

        self.config = config or load_config()
        if (
            not demo and not iter_model_weight_files(self.config.resolved_model_dir(PROJECT_ROOT))
            and DEFAULT_LOCAL_WEIGHTS.is_file()
        ):
            self.config = replace(
                self.config,
                ai=replace(self.config.ai, model_dir=str(DEFAULT_LOCAL_WEIGHTS.parent)),
            )
        self.paths = self.config.resolved_paths(PROJECT_ROOT)
        self.paths.ensure_directories()
        validation_data_dir = self.paths.data_dir / "local_validation"
        self.store = LocalValidationStore(
            validation_data_dir / "prototype_found_items.db",
            validation_data_dir / "images",
            allowed_formats=self.config.ai.allowed_image_formats,
            max_size_mb=self.config.ai.max_image_size_mb,
        )
        seed_items = [
            {
                **item,
                "found_image_path": str(resolve_workspace_path(item["found_image_path"])),
            }
            for item in self.manifest["items"]
        ]
        stored_records = self.store.seed_if_empty(seed_items)
        self.manifest = {"items": [self._manifest_item(record) for record in stored_records]}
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
        self.items_by_id: dict[int, dict[str, Any]] = {}
        found_items = []
        for item in self.manifest["items"]:
            item_id = int(item["record_id"])
            found_path = Path(item["found_image_path"]).resolve()
            if not found_path.is_file():
                raise FileNotFoundError(f"拾得者图片不存在：{found_path}")
            found_item = FoundItem(
                id=item_id,
                finder_id=item["finder_id"] or UNKNOWN_FINDER,
                title=str(item["source_note"]),
                raw_description=str(item["found_text"]),
                location=str(item["found_location"]),
                found_at=datetime.fromisoformat(item["found_at"]),
                image_paths=(str(found_path),),
            )
            found_items.append(found_item)
            self.items_by_id[item_id] = item

        self.found_items = found_items
        matching_config = replace(
            self.config.matching,
            candidate_limit=max(200, self.config.matching.candidate_limit, len(found_items)),
        )
        self.service = MatchingService(
            permissions=PermissionService(),
            lost_items=_UnusedLostRepository(),
            found_items=_InMemoryFoundRepository(found_items),
            results=_UnusedResultRepository(),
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
        self._validation_actor = User(
            id=1,
            username="validation_owner",
            password_hash="local-validation-only",
            display_name="模拟失主",
        )

    @property
    def actor(self) -> User:
        # Only standalone validation scripts omit the desktop session.
        return self.auth.current_user() if self.auth else self._validation_actor

    @staticmethod
    def _manifest_item(record: LocalFoundRecord) -> dict[str, Any]:
        return {
            "id": record.display_id,
            "record_id": record.id,
            "finder_id": record.finder_id,
            "source_note": record.title,
            "found_text": record.description,
            "found_at": record.found_at.isoformat(),
            "found_location": record.location,
            "found_image_path": str(record.image_path),
        }

    def publish_found_item(
        self,
        *,
        title: str,
        description: str,
        image_path: str | Path,
        found_at: datetime,
        location: str,
    ) -> FoundItem:
        """Persist a found record and add it to the live matching candidate pool."""
        actor = self.actor
        PermissionService().require(actor, Action.PUBLISH_FOUND_ITEM)
        stored = self.store.add_record(
            finder_id=actor.id if self.auth else None,
            title=title,
            description=description,
            image_path=image_path,
            found_at=found_at,
            location=location,
        )
        found = FoundItem(
            id=stored.id,
            finder_id=stored.finder_id or UNKNOWN_FINDER,
            title=stored.title,
            raw_description=stored.description,
            location=stored.location,
            found_at=stored.found_at,
            image_paths=(str(stored.image_path),),
        )
        manifest_item = self._manifest_item(stored)
        self.found_items.append(found)
        self.items_by_id[stored.id] = manifest_item
        self.manifest["items"].append(manifest_item)
        return found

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
        image_paths = (image_path,) if image_path else ()
        if not raw_text and not image_paths:
            raise ValidationError("请填写失主描述，或上传失主图片。")
        if not location:
            raise ValidationError("请选择失主遗失地点。")
        query = MatchQuery(
            raw_text=raw_text,
            image_paths=image_paths,
            location=location,
            lost_at=lost_at,
            limit=len(self.found_items),
        )
        return self.service.find_candidates(self.actor, query)


__all__ = [
    "DEMO_MANIFEST",
    "DEFAULT_FUSION_MODEL",
    "DEFAULT_MANIFEST",
    "ValidationMatchingRuntime",
    "resolve_workspace_path",
]
