"""操作日志仓储。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.models.operation_log import OperationLog

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database


class LogRepository:
    """操作日志表的读写接口骨架。"""

    def __init__(self, database: Database) -> None:
        self._database = database

    def append(self, log: OperationLog) -> OperationLog:
        """写入一条操作日志。"""
        raise NotImplementedError("TODO(成员4/成员5)：实现日志写入")

    def list_recent(self, *, limit: int = 100) -> list[OperationLog]:
        """按时间倒序列出最近的操作日志。"""
        raise NotImplementedError("TODO(成员4/成员5)：实现日志查询")


__all__ = ["LogRepository"]
