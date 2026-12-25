"""原型拾得档案与统一仓储之间的导入/迁移工具。

成员四负责把早期工作台的“本机拾得档案”接入统一的 ``found_items`` 表：

- 为没有真实发布者的历史记录准备一个不可登录的档案用户；
- 把图片复制到统一 ``ImageStorage`` 目录，数据库只保存相对路径；
- 保留原型展示编号（``OBJ001`` / ``NEW-XXXX``），便于界面继续显示；
- 已导入的记录不重复导入。

本模块不处理权限，调用方（工作台启动流程）负责选择迁移时机。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from app.models.found_item import FoundItem, FoundItemStatus
from app.models.user import User, UserRole
from app.storage.file_storage import ImageStorage
from app.storage.repositories.found_repository import FoundItemRepository
from app.storage.repositories.user_repository import UserRepository

ARCHIVE_USERNAME = "archive_owner"
ARCHIVE_DISPLAY_NAME = "历史拾得档案"
VALIDATION_USERNAME = "validation_owner"
VALIDATION_DISPLAY_NAME = "模拟失主"
DEMO_FINDER_USERNAME = "finder"
DEMO_FINDER_DISPLAY_NAME = "演示拾得者"


def _ensure_locked_user(
    users: UserRepository,
    *,
    username: str,
    display_name: str,
    active: bool,
) -> User:
    existing = users.get_by_username(username)
    if existing is not None:
        return existing
    return users.add(
        User(
            username=username,
            password_hash="!locked-local-account",
            display_name=display_name,
            role=UserRole.USER,
            is_active=active,
        )
    )


def ensure_archive_user(users: UserRepository) -> User:
    """返回历史档案的归属用户（不存在则创建，账号不可登录）。"""
    return _ensure_locked_user(
        users,
        username=ARCHIVE_USERNAME,
        display_name=ARCHIVE_DISPLAY_NAME,
        active=False,
    )


def ensure_validation_user(users: UserRepository) -> User:
    """返回无登录会话时用于本地验证的模拟失主账号。"""
    return _ensure_locked_user(
        users,
        username=VALIDATION_USERNAME,
        display_name=VALIDATION_DISPLAY_NAME,
        active=True,
    )


def ensure_demo_finder_user(users: UserRepository) -> User:
    """返回演示数据的拾得者账号；正式演示账号由 Accounts.seed_demo 创建。"""
    return _ensure_locked_user(
        users,
        username=DEMO_FINDER_USERNAME,
        display_name=DEMO_FINDER_DISPLAY_NAME,
        active=True,
    )


def seed_found_items_from_manifest(
    items: list[dict[str, Any]],
    *,
    found_repository: FoundItemRepository,
    image_storage: ImageStorage,
    finder_user_id: int,
) -> int:
    """把清单中的拾得记录复制到统一图片目录并写入 ``found_items``。

    返回本次新导入的记录数；已存在相同展示编号的记录会被跳过。
    """
    imported = 0
    for item in items:
        display_id = str(item.get("id") or "").strip() or None
        if display_id is not None and found_repository.get_by_display_id(display_id) is not None:
            continue
        source = Path(str(item["found_image_path"])).expanduser()
        relative_image = image_storage.save_image(source, owner_id=finder_user_id)
        found_at_raw = item.get("found_at")
        found_at = (
            datetime.fromisoformat(str(found_at_raw)) if found_at_raw else None
        )
        found_repository.add(
            FoundItem(
                finder_id=finder_user_id,
                title=str(item["source_note"]),
                raw_description=str(item["found_text"]),
                location=str(item.get("found_location") or "") or None,
                found_at=found_at,
                image_paths=(relative_image.as_posix(),),
                display_id=display_id,
                status=FoundItemStatus.AVAILABLE,
            )
        )
        imported += 1
    return imported


def migrate_local_validation_store(
    local_database_path: Path,
    local_images_dir: Path,
    *,
    found_repository: FoundItemRepository,
    image_storage: ImageStorage,
    users: UserRepository,
    archive_user_id: int,
) -> int:
    """把旧 ``LocalValidationStore`` 中的记录迁移到统一 ``found_items``。

    旧档案不存在或没有记录时返回 0。旧记录若带有仍然存在的 ``finder_id``
    则沿用，否则归到档案用户。
    """
    if not local_database_path.is_file():
        return 0

    # 延迟导入，避免 storage 模块导入时把 AI 预处理依赖带进来。
    from app.storage.local_validation_store import LocalValidationStore

    legacy_store = LocalValidationStore(
        local_database_path,
        local_images_dir,
    )
    records = legacy_store.list_records()
    imported = 0
    for record in records:
        if found_repository.get_by_display_id(record.display_id) is not None:
            continue
        finder_id = archive_user_id
        if record.finder_id is not None and users.get_by_id(int(record.finder_id)) is not None:
            finder_id = int(record.finder_id)
        relative_image = image_storage.save_image(record.image_path, owner_id=finder_id)
        found_repository.add(
            FoundItem(
                finder_id=finder_id,
                title=record.title,
                raw_description=record.description,
                location=record.location or None,
                found_at=record.found_at,
                image_paths=(relative_image.as_posix(),),
                display_id=record.display_id,
                status=FoundItemStatus.AVAILABLE,
            )
        )
        imported += 1
    return imported


__all__ = [
    "ARCHIVE_DISPLAY_NAME",
    "ARCHIVE_USERNAME",
    "DEMO_FINDER_DISPLAY_NAME",
    "DEMO_FINDER_USERNAME",
    "VALIDATION_DISPLAY_NAME",
    "VALIDATION_USERNAME",
    "ensure_archive_user",
    "ensure_demo_finder_user",
    "ensure_validation_user",
    "migrate_local_validation_store",
    "seed_found_items_from_manifest",
]
