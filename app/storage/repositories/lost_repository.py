"""寻物记录仓储。"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from app.models.lost_item import LostItem, LostItemStatus

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database


class LostItemRepository:
    """寻物记录表的读写接口骨架。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, item: LostItem) -> LostItem:
        """新增寻物记录。

        TODO(成员4)：``structured_description`` 与 ``raw_description`` 分开序列化保存。
        """
        raise NotImplementedError("TODO(成员4)：实现寻物记录写入")

    def get_by_id(self, item_id: int) -> LostItem | None:
        """按主键查询寻物记录。"""
        raise NotImplementedError("TODO(成员4)：实现寻物记录查询")

    def list_by_owner(self, owner_id: int, *, limit: int = 50) -> list[LostItem]:
        """列出某个用户发布的寻物记录。"""
        raise NotImplementedError("TODO(成员4)：实现按用户查询")

    def list_candidates(
        self,
        *,
        category: str | None = None,
        since: datetime | None = None,
        limit: int = 200,
    ) -> list[LostItem]:
        """按类别与时间窗口列出可能的寻物记录（匹配模块使用）。"""
        raise NotImplementedError("TODO(成员4)：实现候选查询")

    def update_status(self, item_id: int, status: LostItemStatus) -> None:
        """更新状态；合法状态流转由业务服务层保证。"""
        raise NotImplementedError("TODO(成员4)：实现状态更新")


__all__ = ["LostItemRepository"]
