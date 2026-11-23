"""招领信息业务服务骨架。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from app.models.found_item import FoundItem, FoundItemStatus
from app.models.user import User

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.services.permission_service import PermissionService
    from app.storage.file_storage import ImageStorage
    from app.storage.repositories.found_repository import FoundItemRepository


class FoundItemService:
    """招领信息发布、查询与状态维护。"""

    def __init__(
        self,
        repository: FoundItemRepository,
        image_storage: ImageStorage,
        *,
        permissions: PermissionService | None = None,
    ) -> None:
        self._repository = repository
        self._image_storage = image_storage
        self._permissions = permissions

    def publish(
        self,
        actor: User,
        *,
        title: str,
        raw_description: str,
        category: str | None = None,
        location: str | None = None,
        found_at: datetime | None = None,
        image_paths: Sequence[str] = (),
    ) -> FoundItem:
        """发布招领信息。

        TODO(成员4)：权限校验、图片保存、原始描述与结构化字段分开存储、
        状态初始为 ``available``、写入操作日志。
        """
        raise NotImplementedError("TODO(成员4)：实现招领信息发布")

    def get(self, actor: User, item_id: int) -> FoundItem:
        """读取单条招领信息。"""
        raise NotImplementedError("TODO(成员4)：实现招领信息查询")

    def list_own(
        self,
        actor: User,
        *,
        status: FoundItemStatus | None = None,
        limit: int = 50,
    ) -> list[FoundItem]:
        """列出本人发布的招领信息。"""
        raise NotImplementedError("TODO(成员4)：实现我的招领记录")

    def list_public(
        self,
        *,
        keyword: str | None = None,
        status: FoundItemStatus | None = None,
        limit: int = 50,
    ) -> list[FoundItem]:
        """信息广场查询（默认仅 available）。"""
        raise NotImplementedError("TODO(成员4)：实现公开列表查询")

    def close(self, actor: User, item_id: int) -> FoundItem:
        """关闭本人发布的招领信息（例如物主已私下认领）。"""
        raise NotImplementedError("TODO(成员4)：实现招领信息关闭")


__all__ = ["FoundItemService"]
