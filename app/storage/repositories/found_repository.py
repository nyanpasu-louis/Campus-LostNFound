"""招领记录仓储。"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from app.models.found_item import FoundItem, FoundItemStatus

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database


class FoundItemRepository:
    """招领记录表的读写接口骨架。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, item: FoundItem) -> FoundItem:
        """新增招领记录。TODO(成员4)：图片相对路径以 JSON 数组保存。"""
        raise NotImplementedError("TODO(成员4)：实现招领记录写入")

    def get_by_id(self, item_id: int) -> FoundItem | None:
        """按主键查询招领记录。"""
        raise NotImplementedError("TODO(成员4)：实现招领记录查询")

    def list_by_finder(self, finder_id: int, *, limit: int = 50) -> list[FoundItem]:
        """列出某个用户发布的招领记录。"""
        raise NotImplementedError("TODO(成员4)：实现按用户查询")

    def list_open_candidates(
        self,
        *,
        category: str | None = None,
        since: datetime | None = None,
        limit: int = 200,
    ) -> list[FoundItem]:
        """列出可参与匹配的招领记录（默认仅 available 状态）。"""
        raise NotImplementedError("TODO(成员4)：实现候选查询")

    def update_status(self, item_id: int, status: FoundItemStatus) -> None:
        """更新状态；合法状态流转由业务服务层保证。"""
        raise NotImplementedError("TODO(成员4)：实现状态更新")


__all__ = ["FoundItemRepository"]
