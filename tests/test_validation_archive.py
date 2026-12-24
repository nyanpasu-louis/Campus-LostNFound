"""成员四统一仓储接入测试：原型档案迁移、发布持久化与图片路径解析。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from app.core.config import load_config
from app.core.exceptions import ValidationError
from app.models.user import User, UserRole
from app.services.admin_service import AdminService
from app.services.permission_service import PermissionService
from app.storage.local_validation_store import LocalValidationStore

LOCAL_TZ = timezone(timedelta(hours=8))


def _make_runtime(tmp_path: Path, config_file: Path, monkeypatch, *, bundled: bool = True):
    from app.ui import validation_matching

    config = load_config(
        config_file,
        env={
            "CAMPUS_LOST_FOUND_DATA_DIR": str(tmp_path),
            "CAMPUS_LOST_FOUND_MODEL_DIR": str(tmp_path / "weights"),
        },
    )
    monkeypatch.setattr(validation_matching, "DEFAULT_LOCAL_WEIGHTS", tmp_path / "missing.pt")
    return validation_matching.ValidationMatchingRuntime(
        config=config,
        bundled_samples=bundled,
        fusion_model_path=tmp_path / "missing-fusion.json",
    )


def test_runtime_seeds_manifest_into_unified_found_items(
    tmp_path: Path,
    config_file: Path,
    monkeypatch,
) -> None:
    runtime = _make_runtime(tmp_path, config_file, monkeypatch)

    assert runtime.found_repository.count() == 3
    assert len(runtime.found_items) == 3
    assert len(runtime.store.list_records()) == 3

    stored = runtime.found_repository.list_all()
    assert {item.display_id for item in stored} == {"样本 01", "样本 02", "样本 03"}
    assert all(item.finder_id == runtime.archive_user.id for item in stored)
    for item in stored:
        for relative_path in item.image_paths:
            assert not Path(relative_path).is_absolute()
            assert Path(relative_path).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    for item in runtime.found_items:
        assert Path(item.image_paths[0]).is_absolute()
        assert Path(item.image_paths[0]).is_file()


def test_runtime_publish_persists_to_unified_repository(
    tmp_path: Path,
    config_file: Path,
    project_root: Path,
    monkeypatch,
) -> None:
    runtime = _make_runtime(tmp_path, config_file, monkeypatch)
    source = project_root / "tests" / "fixtures" / "matching" / "thermos.jpg"
    published = runtime.publish_found_item(
        title="紫色数据线",
        description="紫色编织 USB-C 充电线，带白色理线带",
        image_path=source,
        found_at=datetime(2026, 12, 11, 14, 0, tzinfo=LOCAL_TZ),
        location="沙河校区教学实验综合楼北楼三层305室",
    )

    assert published.display_id is not None and published.display_id.startswith("NEW-")
    assert runtime.found_repository.count() == 4
    assert len(runtime.found_items) == 4
    assert runtime.store.list_records()[-1].title == "紫色数据线"

    stored = runtime.found_repository.get_by_id(published.id)
    assert stored is not None
    assert stored.title == "紫色数据线"
    assert stored.finder_id == runtime.actor.id
    assert all(not Path(path).is_absolute() for path in stored.image_paths)
    assert Path(published.image_paths[0]).is_file()

    restarted = _make_runtime(tmp_path, config_file, monkeypatch)
    assert restarted.found_repository.count() == 4
    assert len(restarted.found_items) == 4
    restored = restarted.found_repository.get_by_id(published.id)
    assert restored is not None
    assert restored.title == "紫色数据线"

    result = runtime.run(
        raw_text=published.raw_description,
        image_path=None,
        lost_at=published.found_at or datetime.now(LOCAL_TZ),
        location=published.location or "",
    )
    assert any(candidate.found_item_id == published.id for candidate in result.candidates)


def test_runtime_publish_validates_before_copying_image(
    tmp_path: Path,
    config_file: Path,
    project_root: Path,
    monkeypatch,
) -> None:
    runtime = _make_runtime(tmp_path, config_file, monkeypatch)
    source = project_root / "tests" / "fixtures" / "matching" / "thermos.jpg"
    before = list(runtime.image_storage.images_dir.rglob("*"))

    with pytest.raises(ValidationError):
        runtime.publish_found_item(
            title="长" * 101,
            description="有效描述",
            image_path=source,
            found_at=datetime(2026, 12, 11, 14, 0, tzinfo=LOCAL_TZ),
            location="教学楼",
        )

    assert runtime.found_repository.count() == 3
    assert list(runtime.image_storage.images_dir.rglob("*")) == before


def test_admin_user_list_hides_system_archive_accounts(
    tmp_path: Path,
    config_file: Path,
    monkeypatch,
) -> None:
    runtime = _make_runtime(tmp_path, config_file, monkeypatch)
    admin = runtime.users.add(
        User(
            username="admin01",
            password_hash="!test-hash",
            display_name="管理员",
            role=UserRole.ADMIN,
        )
    )
    service = AdminService(
        runtime.users,
        runtime.logs,
        runtime.database,
        permissions=PermissionService(),
    )
    assert [user.username for user in service.list_users(admin)] == ["admin01"]


def test_runtime_migrates_legacy_local_validation_store(
    tmp_path: Path,
    config_file: Path,
    project_root: Path,
    monkeypatch,
) -> None:
    legacy_dir = tmp_path / "local_validation"
    legacy_store = LocalValidationStore(
        legacy_dir / "prototype_found_items.db",
        legacy_dir / "images",
    )
    legacy_store.seed_if_empty(
        [
            {
                "id": "OBJ-LEGACY",
                "source_note": "旧档案雨伞",
                "found_text": "黑色长柄雨伞，弯曲手柄",
                "found_at": "2026-11-26T14:30:00+08:00",
                "found_location": "西土城路校区教三楼",
                "found_image_path": str(
                    project_root / "tests" / "fixtures" / "matching" / "umbrella.jpg"
                ),
            }
        ]
    )

    runtime = _make_runtime(tmp_path, config_file, monkeypatch)

    assert runtime.found_repository.count() == 1
    stored = runtime.found_repository.list_all()[0]
    assert stored.display_id == "OBJ-LEGACY"
    assert stored.title == "旧档案雨伞"
    assert stored.finder_id == runtime.archive_user.id
    assert Path(runtime.found_items[0].image_paths[0]).is_file()
    assert not Path(stored.image_paths[0]).is_absolute()
    assert "local_validation" not in stored.image_paths[0]
