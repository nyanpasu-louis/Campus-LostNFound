"""操作日志仓储。

操作日志用于审计追溯，只允许记录动作、对象与非敏感摘要；密码、密钥与完整
联系方式不得写入 ``detail_json``。
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from app.core.exceptions import StorageError
from app.models.operation_log import OperationLog
from app.storage.repositories._mapping import (
    datetime_to_text,
    json_dumps,
    json_loads,
    required_datetime,
)

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database

_INSERT_SQL = """
    INSERT INTO operation_logs (actor_id, action, target_type, target_id, detail_json, created_at)
    VALUES (?, ?, ?, ?, ?, ?)
"""


def _row_to_log(row: sqlite3.Row) -> OperationLog:
    """把 ``sqlite3.Row`` 映射为操作日志。"""
    detail: Any = json_loads(row["detail_json"], default={}, field="operation_logs.detail_json")
    if not isinstance(detail, dict):
        raise StorageError("数据库中的操作日志 detail_json 不是对象")
    return OperationLog(
        id=int(row["id"]),
        actor_id=int(row["actor_id"]) if row["actor_id"] is not None else None,
        action=row["action"],
        target_type=row["target_type"],
        target_id=int(row["target_id"]) if row["target_id"] is not None else None,
        detail=detail,
        created_at=required_datetime(row["created_at"], field="operation_logs.created_at"),
    )


class LogRepository:
    """操作日志表的读写实现。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def append(self, log: OperationLog) -> OperationLog:
        """写入一条操作日志并回填主键。"""
        new_id = self._database.execute_insert(
            _INSERT_SQL,
            (
                log.actor_id,
                log.action,
                log.target_type,
                log.target_id,
                json_dumps(log.detail),
                datetime_to_text(log.created_at),
            ),
        )
        return replace(log, id=new_id)

    def list_recent(self, *, limit: int = 100) -> list[OperationLog]:
        """按时间倒序列出最近的操作日志。"""
        rows = self._database.query_all(
            "SELECT id, actor_id, action, target_type, target_id, detail_json, created_at "
            "FROM operation_logs ORDER BY created_at DESC, id DESC LIMIT ?",
            (max(1, min(int(limit), 500)),),
        )
        return [_row_to_log(row) for row in rows]


__all__ = ["LogRepository"]
