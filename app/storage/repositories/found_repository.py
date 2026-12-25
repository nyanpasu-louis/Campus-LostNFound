"""招领记录仓储。

``found_items`` 表只保存图片相对路径；可匹配候选默认限定为
``available`` 状态，避免把已交还的记录再次推荐给失主。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from app.core.exceptions import NotFoundError
from app.models.found_item import FoundItem, FoundItemStatus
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
    "id, display_id, finder_id, title, raw_description, structured_description_json, "
    "category, location, found_at, image_paths_json, status, created_at, updated_at"
)
_INSERT_SQL = """
    INSERT INTO found_items (
        display_id, finder_id, title, raw_description, structured_description_json, category,
        location, found_at, image_paths_json, status, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _row_to_item(row: sqlite3.Row) -> FoundItem:
    """把 ``sqlite3.Row`` 映射为招领记录。"""
    raw_description = row["raw_description"]
    return FoundItem(
        id=int(row["id"]),
        display_id=row["display_id"],
        finder_id=int(row["finder_id"]),
        title=row["title"],
        raw_description=raw_description,
        structured_description=structured_from_json(
            row["structured_description_json"],
            raw_description=raw_description,
        ),
        category=row["category"],
        location=row["location"],
        found_at=text_to_datetime(row["found_at"]),
        image_paths=images_from_json(row["image_paths_json"]),
        status=row["status"],
        created_at=required_datetime(row["created_at"], field="found_items.created_at"),
        updated_at=required_datetime(row["updated_at"], field="found_items.updated_at"),
    )


class FoundItemRepository:
    """招领记录表的读写实现。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, item: FoundItem) -> FoundItem:
        """新增招领记录并回填主键。"""
        new_id = self._database.execute_insert(
            _INSERT_SQL,
            (
                item.display_id,
                item.finder_id,
                item.title,
                item.raw_description,
                structured_to_json(item.structured_description),
                item.category,
                item.location,
                datetime_to_text(item.found_at),
                images_to_json(item.image_paths),
                item.status.value,
                datetime_to_text(item.created_at),
                datetime_to_text(item.updated_at),
            ),
        )
        item.id = new_id
        return item

    def get_by_id(self, item_id: int) -> FoundItem | None:
        """按主键查询；不存在返回 ``None``。"""
        row = self._database.query_one(
            f"SELECT {_COLUMNS} FROM found_items WHERE deleted_at IS NULL AND id = ?",
            (item_id,),
        )
        return None if row is None else _row_to_item(row)

    def list_by_finder(
        self,
        finder_id: int,
        *,
        status: FoundItemStatus | None = None,
        limit: int = 50,
    ) -> list[FoundItem]:
        """列出某个用户发布的招领记录，可按状态过滤。"""
        parameters: list[object] = [finder_id]
        where = "WHERE deleted_at IS NULL AND finder_id = ?"
        if status is not None:
            where += " AND status = ?"
            parameters.append(status.value)
        parameters.append(max(1, min(int(limit), 500)))
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM found_items {where} "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            parameters,
        )
        return [_row_to_item(row) for row in rows]

    def list_open_candidates(
        self,
        *,
        category: str | None = None,
        since: datetime | None = None,
        limit: int = 200,
    ) -> list[FoundItem]:
        """列出可参与匹配的招领记录（仅 ``available``）。"""
        parameters: list[object] = [FoundItemStatus.AVAILABLE.value]
        where = "WHERE deleted_at IS NULL AND status = ?"
        if category:
            where += " AND category = ?"
            parameters.append(category)
        if since is not None:
            where += " AND COALESCE(found_at, created_at) >= ?"
            parameters.append(datetime_to_text(since))
        parameters.append(max(1, min(int(limit), 1000)))
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM found_items {where} "
            "ORDER BY COALESCE(found_at, created_at) DESC, id DESC LIMIT ?",
            parameters,
        )
        return [_row_to_item(row) for row in rows]

    def search(
        self,
        *,
        keyword: str | None = None,
        status: FoundItemStatus | None = None,
        limit: int = 50,
    ) -> list[FoundItem]:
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
            f"SELECT {_COLUMNS} FROM found_items {where} "
            "ORDER BY created_at DESC, id DESC LIMIT ?",
            parameters,
        )
        return [_row_to_item(row) for row in rows]

    def count(self, *, include_deleted: bool = False) -> int:
        """返回招领记录总数（所有状态）。"""
        where = "" if include_deleted else " WHERE deleted_at IS NULL"
        row = self._database.query_one("SELECT COUNT(*) AS total FROM found_items" + where)
        return int(row["total"]) if row is not None else 0

    def list_all(self, *, limit: int = 500) -> list[FoundItem]:
        """按主键顺序列出招领记录（本地档案页使用）。"""
        rows = self._database.query_all(
            f"SELECT {_COLUMNS} FROM found_items WHERE deleted_at IS NULL ORDER BY id LIMIT ?",
            (max(1, min(int(limit), 1000)),),
        )
        return [_row_to_item(row) for row in rows]

    def display_id_taken(self, display_id: str) -> bool:
        # 逻辑删除的样本仍占用编号，重启时不可再次导入。
        return self._database.query_one(
            "SELECT id FROM found_items WHERE display_id = ?", (display_id,)
        ) is not None

    def get_by_display_id(self, display_id: str) -> FoundItem | None:
        """按展示编号查询；用于原型档案导入时去重。"""
        row = self._database.query_one(
            f"SELECT {_COLUMNS} FROM found_items WHERE deleted_at IS NULL AND display_id = ?",
            (display_id,),
        )
        return None if row is None else _row_to_item(row)

    def change(self, item: FoundItem, *, delete: bool = False) -> None:
        persist_change(self._database, item, delete=delete)

    def update_status(self, item_id: int, status: FoundItemStatus) -> None:
        """更新状态；合法状态流转由业务服务层保证。"""
        affected = self._database.execute(
            "UPDATE found_items SET status = ?, updated_at = ? WHERE deleted_at IS NULL AND id = ?",
            (status.value, datetime_to_text(utc_now()), item_id),
        )
        if affected == 0:
            raise NotFoundError(f"招领记录不存在：{item_id}")

    def reassign_finder(
        self,
        display_ids: Sequence[str],
        *,
        expected_finder_id: int,
        new_finder_id: int,
    ) -> int:
        """仅为指定的导入记录更新拾得者，不触碰用户自行发布的记录。"""
        identifiers = tuple(dict.fromkeys(value.strip() for value in display_ids if value.strip()))
        if not identifiers or expected_finder_id == new_finder_id:
            return 0
        placeholders = ", ".join("?" for _ in identifiers)
        return self._database.execute(
            f"UPDATE found_items SET finder_id = ?, updated_at = ? "
            f"WHERE deleted_at IS NULL AND finder_id = ? AND display_id IN ({placeholders})",
            (
                new_finder_id,
                datetime_to_text(utc_now()),
                expected_finder_id,
                *identifiers,
            ),
        )

    def close_if_available(self, item_id: int) -> bool:
        """仅当记录为 ``available`` 且没有活跃认领申请时关闭。

        条件更新把“状态检查 + 认领检查 + 写入”合并为一条 SQL，和认领事务
        并发时由 SQLite 写锁串行化，避免关闭后留下待审核申请。
        """
        affected = self._database.execute(
            "UPDATE found_items SET status = ?, updated_at = ? "
            "WHERE deleted_at IS NULL AND id = ? AND status = ? AND NOT EXISTS ("
            "SELECT 1 FROM claims WHERE found_item_id = ? "
            "AND status IN ('pending_review', 'approved'))",
            (
                FoundItemStatus.CLOSED.value,
                datetime_to_text(utc_now()),
                item_id,
                FoundItemStatus.AVAILABLE.value,
                item_id,
            ),
        )
        return affected > 0


__all__ = ["FoundItemRepository"]
