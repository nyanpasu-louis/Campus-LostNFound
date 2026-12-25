"""寻物记录仓储。

``lost_items`` 表只保存图片相对路径与结构化描述 JSON；映射工作集中在
``_row_to_item``，业务层拿到的始终是 :class:`LostItem`。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from app.core.exceptions import NotFoundError
from app.models.lost_item import LostItem, LostItemStatus
from app.storage.repositories._mapping import (
    datetime_to_text,
    images_from_json,
    images_to_json,
    like_pattern,
    required_datetime,
    structured_from_json,
    structured_to_json,
    text_to_datetime,
)
from app.storage.repositories.item_changes import persist_change
from app.utils.time_utils import utc_now

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database

_COLUMNS = (
    "id, owner_id, title, raw_description, structured_description_json, category, "
    "location, lost_at, image_paths_json, status, created_at, updated_at"
)
_INSERT_SQL = """
    INSERT INTO lost_items (
        owner_id, title, raw_description, structured_description_json, category,
        location, lost_at, image_paths_json, status, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
_ACTIVE_STATUSES = (LostItemStatus.OPEN.value, LostItemStatus.MATCHED.value)


def _row_to_item(row: sqlite3.Row) -> LostItem:
    """把 ``sqlite3.Row`` 映射为寻物记录。"""
    raw_description = row["raw_description"]
    return LostItem(
        id=int(row["id"]),
        owner_id=int(row["owner_id"]),
        title=row["title"],
        raw_description=raw_description,
        structured_description=structured_from_json(
            row["structured_description_json"],
            raw_description=raw_description,
        ),
        category=row["category"],
        location=row["location"],
        lost_at=text_to_datetime(row["lost_at"]),
        image_paths=images_from_json(row["image_paths_json"]),
        status=row["status"],
        created_at=required_datetime(row["created_at"], field="lost_items.created_at"),
        updated_at=required_datetime(row["updated_at"], field="lost_items.updated_at"),
    )


class LostItemRepository:
    """寻物记录表的读写实现。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, item: LostItem) -> LostItem:
        """新增寻物记录并回填主键。"""
        new_id = self._database.execute_insert(
            _INSERT_SQL,
            (
                item.owner_id,
                item.title,
                item.raw_description,
                structured_to_json(item.structured_description),
                item.category,
                item.location,
                datetime_to_text(item.lost_at),
                images_to_json(item.image_paths),
                item.status.value,
                datetime_to_text(item.created_at),
                datetime_to_text(item.updated_at),
            ),
        )
        item.id = new_id
        return item

    def get_by_id(self, item_id: int) -> LostItem | None:
        """按主键查询；不存在返回 ``None``。"""
        row = self._database.query_one(
            f"SELECT {_COLUMNS} FROM lost_items WHERE deleted_at IS NULL AND id = ?",
            (item_id,),
        )
        return None if row is None else _row_to_item(row)

    def list_by_owner(
        self,
        owner_id: int,
        *,
        status: LostItemStatus | None = None,
        limit: int = 50,
    ) -> list[LostItem]:
        """列出某个用户发布的寻物记录，可按状态过滤。"""
        parameters: list[object] = [owner_id]
        where = "WHERE deleted_at IS NULL AND owner_id = ?"
        if status is not None:
            where += " AND status = ?"
            parameters.append(status.value)
        parameters.append(max(1, min(int(limit), 500)))
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM lost_items {where} "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            parameters,
        )
        return [_row_to_item(row) for row in rows]

    def list_all(self, *, limit: int = 100) -> list[LostItem]:
        """列出最近的失主查询记录（管理员视图使用）。"""
        return self.search(limit=limit)

    def list_candidates(
        self,
        *,
        category: str | None = None,
        since: datetime | None = None,
        limit: int = 200,
    ) -> list[LostItem]:
        """列出可参与匹配的寻物记录（仅 open / matched）。"""
        parameters: list[object] = [*_ACTIVE_STATUSES]
        where = "WHERE deleted_at IS NULL AND status IN (?, ?)"
        if category:
            where += " AND category = ?"
            parameters.append(category)
        if since is not None:
            where += " AND COALESCE(lost_at, created_at) >= ?"
            parameters.append(datetime_to_text(since))
        parameters.append(max(1, min(int(limit), 1000)))
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM lost_items {where} "
            "ORDER BY COALESCE(lost_at, created_at) DESC, id DESC LIMIT ?",
            parameters,
        )
        return [_row_to_item(row) for row in rows]

    def search(
        self,
        *,
        keyword: str | None = None,
        status: LostItemStatus | None = None,
        limit: int = 50,
    ) -> list[LostItem]:
        """信息广场查询：关键词匹配标题、描述、类别与地点。"""
        parameters: list[object] = []
        conditions: list[str] = ["deleted_at IS NULL"]
        if status is not None:
            conditions.append("status = ?")
            parameters.append(status.value)
        if keyword is not None and keyword.strip():
            pattern = like_pattern(keyword.strip())
            conditions.append(
                "(title LIKE ? ESCAPE '\\' OR raw_description LIKE ? ESCAPE '\\' "
                "OR category LIKE ? ESCAPE '\\' OR location LIKE ? ESCAPE '\\')"
            )
            parameters.extend((pattern, pattern, pattern, pattern))
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        parameters.append(max(1, min(int(limit), 500)))
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM lost_items {where} "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            parameters,
        )
        return [_row_to_item(row) for row in rows]

    def change(self, item: LostItem, *, delete: bool = False) -> None:
        persist_change(self._database, item, delete=delete)

    def update_status(self, item_id: int, status: LostItemStatus) -> None:
        """更新状态；合法状态流转由业务服务层保证。"""
        affected = self._database.execute(
            "UPDATE lost_items SET status = ?, updated_at = ? WHERE deleted_at IS NULL AND id = ?",
            (status.value, datetime_to_text(utc_now()), item_id),
        )
        if affected == 0:
            raise NotFoundError(f"寻物记录不存在：{item_id}")

    def update_status_if(
        self,
        item_id: int,
        status: LostItemStatus,
        *,
        expected: Sequence[LostItemStatus],
    ) -> bool:
        """仅当前状态属于 ``expected`` 时更新，返回是否更新成功。

        用于“关闭记录”等需要与认领事务并发竞争的场景：条件更新是单条 SQL，
        会等待写锁并在锁内重新判断状态，避免读到旧状态后覆盖新状态。
        """
        if not expected:
            return False
        placeholders = ", ".join("?" for _ in expected)
        affected = self._database.execute(
            f"UPDATE lost_items SET status = ?, updated_at = ? "
            f"WHERE deleted_at IS NULL AND id = ? AND status IN ({placeholders})",
            (
                status.value,
                datetime_to_text(utc_now()),
                item_id,
                *(item.value for item in expected),
            ),
        )
        return affected > 0


__all__ = ["LostItemRepository"]
