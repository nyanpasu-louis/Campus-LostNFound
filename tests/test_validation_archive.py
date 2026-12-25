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


def _make_runtime(
    tmp_path: Path,
    config_file: Path,
    monkeypatch,
    *,
    bundled: bool = True,
    manifest_path: Path | None = None,
    demo: bool = False,
):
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
        manifest_path=manifest_path or tmp_path / "missing-manifest.json",
        fusion_model_path=tmp_path / "missing-fusion.json",
        demo=demo,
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


def test_demo_uses_workspace_weights_and_keeps_database_temporary(
    tmp_path: Path,
    config_file: Path,
    monkeypatch,
) -> None:
    from app.ui import validation_matching

    data_dir = tmp_path / "demo-data"
    checkpoint = tmp_path / "workspace-model" / "clip_cn_rn50.pt"
    checkpoint.parent.mkdir()
    checkpoint.write_bytes(b"test checkpoint")
    config = load_config(
        config_file,
        env={
            "CAMPUS_LOST_FOUND_DATA_DIR": str(data_dir),
            "CAMPUS_LOST_FOUND_MODEL_DIR": str(data_dir / "models"),
        },
    )
    monkeypatch.setattr(validation_matching, "DEFAULT_LOCAL_WEIGHTS", checkpoint)

    runtime = validation_matching.ValidationMatchingRuntime(
        config=config,
        bundled_samples=False,
        manifest_path=tmp_path / "missing-manifest.json",
        fusion_model_path=tmp_path / "missing-fusion.json",
        demo=True,
    )

    assert runtime.model_manager.model_dir == checkpoint.parent.resolve()
    assert runtime.local_model_available
    assert runtime.paths.database_file.is_relative_to(data_dir)
    assert runtime.paths.images_dir.is_relative_to(data_dir)
    assert runtime.paths.features_dir.is_relative_to(data_dir)


def test_runtime_imports_complete_40_item_manifest_once(
    tmp_path: Path,
    config_file: Path,
    project_root: Path,
    monkeypatch,
) -> None:
    manifest = project_root / "tests" / "fixtures" / "collected_40" / "manifest.json"
    runtime = _make_runtime(
        tmp_path,
        config_file,
        monkeypatch,
        bundled=False,
        manifest_path=manifest,
    )

    assert runtime.found_repository.count() == 40
    assert len(runtime.found_items) == 40
    assert {item.finder_id for item in runtime.found_repository.list_all()} == {
        runtime.archive_user.id
    }

    restarted = _make_runtime(
        tmp_path,
        config_file,
        monkeypatch,
        bundled=False,
        manifest_path=manifest,
    )
    assert restarted.found_repository.count() == 40


def test_runtime_assigns_manifest_samples_to_first_active_regular_user(
    tmp_path: Path,
    config_file: Path,
    project_root: Path,
    monkeypatch,
) -> None:
    manifest = project_root / "tests" / "fixtures" / "collected_40" / "manifest.json"
    initial = _make_runtime(
        tmp_path,
        config_file,
        monkeypatch,
        bundled=False,
        manifest_path=tmp_path / "missing-manifest.json",
    )
    initial.users.add(
        User(
            username="sample_admin",
            password_hash="scrypt$test$hash",
            display_name="管理员",
            role=UserRole.ADMIN,
        )
    )
    first_regular = initial.users.add(
        User(
            username="sample_finder",
            password_hash="scrypt$test$hash",
            display_name="拾得者",
        )
    )
    claimant = initial.users.add(
        User(
            username="sample_claimant",
            password_hash="scrypt$test$hash",
            display_name="失主",
        )
    )

    runtime = _make_runtime(
        tmp_path,
        config_file,
        monkeypatch,
        bundled=False,
        manifest_path=manifest,
    )

    assert runtime.found_repository.count() == 40
    assert {item.finder_id for item in runtime.found_repository.list_all()} == {
        first_regular.id
    }
    lost_item = runtime.lost_items.publish(
        claimant,
        title="丢失蓝色笔记本",
        raw_description="蓝色封皮的笔记本，内页写有课程笔记",
    )
    found_item = runtime.found_repository.list_all()[0]
    submitted = runtime.claims.submit(
        claimant,
        lost_item_id=lost_item.id,
        found_item_id=found_item.id,
        message="封面内侧有我的姓名",
    )
    assert submitted.found_item_id == found_item.id
    assert runtime.claims.list_received(first_regular)[0].id == submitted.id
    reviewed = runtime.claims.review(first_regular, submitted.id, approved=True)
    assert reviewed.status.value == "approved"
    completed = runtime.claims.complete_handover(first_regular, submitted.id)
    assert completed.status.value == "completed"
    assert runtime.found_repository.get_by_id(found_item.id).status.value == "returned"

    restarted = _make_runtime(
        tmp_path,
        config_file,
        monkeypatch,
        bundled=False,
        manifest_path=manifest,
    )
    assert {item.finder_id for item in restarted.found_repository.list_all()} == {
        first_regular.id
    }


def test_runtime_without_complete_manifest_starts_with_empty_found_pool(
    tmp_path: Path,
    config_file: Path,
    monkeypatch,
) -> None:
    runtime = _make_runtime(
        tmp_path,
        config_file,
        monkeypatch,
        bundled=False,
        manifest_path=tmp_path / "missing-manifest.json",
    )

    assert runtime.found_repository.count() == 0
    assert runtime.found_items == []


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

    assert published.display_id == "OBJ001"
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
    assert result.run_id is not None
    lost_records = runtime.lost_repository.list_by_owner(int(runtime.actor.id))
    assert len(lost_records) == 1
    saved_history = runtime.matching_repository.list_for_lost_item(int(lost_records[0].id))
    assert len(saved_history) == 1
    assert saved_history[0].run_id == result.run_id
    assert any(candidate.found_item_id == published.id for candidate in saved_history[0].candidates)


def test_new_found_display_ids_continue_after_imported_obj_records(
    tmp_path: Path,
    config_file: Path,
    project_root: Path,
    monkeypatch,
) -> None:
    manifest = project_root / "tests" / "fixtures" / "collected_40" / "manifest.json"
    runtime = _make_runtime(
        tmp_path,
        config_file,
        monkeypatch,
        bundled=False,
        manifest_path=manifest,
    )
    image = project_root / "tests" / "fixtures" / "matching" / "thermos.jpg"

    first = runtime.publish_found_item(
        title="自用演示保温杯",
        description="银色保温瓶，黑色杯盖",
        image_path=image,
        found_at=datetime(2026, 12, 5, 4, 0, tzinfo=LOCAL_TZ),
        location="西土城路校区教三楼",
    )
    assert first.display_id == "OBJ041"

    restarted = _make_runtime(
        tmp_path,
        config_file,
        monkeypatch,
        bundled=False,
        manifest_path=manifest,
    )
    second = restarted.publish_found_item(
        title="自用演示充电器",
        description="白色手机充电器",
        image_path=image,
        found_at=datetime(2026, 12, 5, 5, 0, tzinfo=LOCAL_TZ),
        location="西土城路校区教三楼",
    )
    assert second.display_id == "OBJ042"

def test_photo_only_query_history_and_soft_close_survive_restart(
    tmp_path: Path,
    config_file: Path,
    project_root: Path,
    monkeypatch,
) -> None:
    runtime = _make_runtime(tmp_path, config_file, monkeypatch)
    source = project_root / "tests" / "fixtures" / "matching" / "thermos.jpg"
    published = runtime.publish_found_item(
        title="自用演示保温杯",
        description="银色保温瓶，黑色杯盖",
        image_path=source,
        found_at=datetime(2026, 12, 11, 14, 0, tzinfo=LOCAL_TZ),
        location="沙河校区教学实验综合楼北楼三层",
    )

    result = runtime.run(
        raw_text="",
        image_path=str(source),
        lost_at=datetime(2026, 12, 11, 15, 0, tzinfo=LOCAL_TZ),
        location="沙河校区教学实验综合楼北楼三层",
    )
    lost_records = runtime.lost_repository.list_by_owner(int(runtime.actor.id))
    query = lost_records[0]
    assert query.raw_description == ""
    assert query.image_paths
    assert result.run_id is not None
    assert any(candidate.found_item_id == published.id for candidate in result.candidates)

    stored_image = runtime.image_storage.absolute_path(runtime.found_repository.get_by_id(
        int(published.id)
    ).image_paths[0])
    runtime.close_found_item(int(published.id))
    assert runtime.found_repository.get_by_id(int(published.id)).status.value == "closed"
    assert stored_image.is_file()

    restarted = _make_runtime(tmp_path, config_file, monkeypatch)
    history = restarted.matching_repository.list_for_lost_item(int(query.id))
    assert len(history) == 1
    assert history[0].run_id == result.run_id
    next_result = restarted.service.run_for_lost_item(restarted.actor, int(query.id))
    assert all(candidate.found_item_id != published.id for candidate in next_result.candidates)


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
