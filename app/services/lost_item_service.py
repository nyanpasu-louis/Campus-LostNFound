"""寻物信息业务服务骨架。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from app.models.lost_item import LostItem, LostItemStatus
from app.models.user import User

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.services.permission_service import PermissionService
    from app.storage.file_storage import ImageStorage
    from app.storage.repositories.lost_repository import LostItemRepository


class LostItemService:
    """寻物信息发布、查询与关闭。"""

    def __init__(
        self,
        repository: LostItemRepository,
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
        lost_at: datetime | None = None,
        image_paths: Sequence[str] = (),
    ) -> LostItem:
        """发布寻物信息。

        TODO(成员4)：
        1. ``permissions.require(actor, Action.PUBLISH_LOST_ITEM)``；
        2. 校验输入并保存图片（只存相对路径）；
        3. 原始描述单独保存，LLM 结构化结果需用户确认后才写入；
        4. 写入操作日志。
        """
        raise NotImplementedError("TODO(成员4)：实现寻物信息发布")

    def get(self, actor: User, item_id: int) -> LostItem:
        """读取单条寻物信息。TODO(成员4)：校验可见性（本人或公开信息）。"""
        raise NotImplementedError("TODO(成员4)：实现寻物信息查询")

    def list_own(
        self,
        actor: User,
        *,
        status: LostItemStatus | None = None,
        limit: int = 50,
    ) -> list[LostItem]:
        """列出本人发布的寻物信息。"""
        raise NotImplementedError("TODO(成员4)：实现我的寻物记录")

    def list_public(
        self,
        *,
        keyword: str | None = None,
        status: LostItemStatus | None = None,
        limit: int = 50,
    ) -> list[LostItem]:
        """信息广场查询（仅返回可公开字段）。"""
        raise NotImplementedError("TODO(成员4)：实现公开列表查询")

    def close(self, actor: User, item_id: int) -> LostItem:
        """关闭本人发布的寻物信息。"""
        raise NotImplementedError("TODO(成员4)：实现寻物信息关闭")


__all__ = ["LostItemService"]
