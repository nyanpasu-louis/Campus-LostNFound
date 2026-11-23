"""SQLite 连接管理。

设计要点：
- 每次操作使用独立连接，避免 SQLite 连接跨线程使用导致的问题；
- 统一开启外键、WAL 与忙等待超时，缓解 macOS / Windows 下的文件锁差异；
- 所有底层 ``sqlite3.Error`` 都转换为 :class:`StorageError`，避免泄漏实现细节。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from app.core.exceptions import StorageError


class Database:
    """SQLite 数据库访问入口。"""

    def __init__(
        self,
        database_path: str | Path,
        *,
        timeout: float = 30.0,
        create_parent: bool = True,
    ) -> None:
        self._path = Path(database_path)
        self._timeout = timeout
        self._create_parent = create_parent

    @property
    def path(self) -> Path:
        return self._path

    def exists(self) -> bool:
        return self._path.exists()

    def connect(self) -> sqlite3.Connection:
        """创建并配置新连接；调用方负责关闭。"""
        try:
            if self._create_parent:
                self._path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self._path, timeout=self._timeout)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(f"PRAGMA busy_timeout = {int(self._timeout * 1000)}")
        except (sqlite3.Error, OSError) as exc:
            raise StorageError(
                f"无法连接数据库：{self._path}",
                details={"error": str(exc)},
            ) from exc
        return connection

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """自动关闭连接的上下文管理器。"""
        connection = self.connect()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """显式事务；发生异常时回滚并重新抛出。"""
        with self.connection() as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> int:
        """执行写操作并提交，返回受影响行数。"""
        with self.connection() as connection:
            try:
                cursor = connection.execute(sql, parameters)
                connection.commit()
                return cursor.rowcount
            except sqlite3.Error as exc:
                connection.rollback()
                raise StorageError(
                    "数据库写入失败",
                    details={"error": str(exc)},
                ) from exc

    def execute_insert(self, sql: str, parameters: Sequence[Any] = ()) -> int:
        """执行 INSERT 并返回新记录主键。"""
        with self.connection() as connection:
            try:
                cursor = connection.execute(sql, parameters)
                connection.commit()
            except sqlite3.Error as exc:
                connection.rollback()
                raise StorageError(
                    "数据库写入失败",
                    details={"error": str(exc)},
                ) from exc
        if cursor.lastrowid is None:  # pragma: no cover - sqlite 正常返回主键
            raise StorageError("插入记录后未获得主键")
        return int(cursor.lastrowid)

    def query_all(self, sql: str, parameters: Sequence[Any] = ()) -> list[sqlite3.Row]:
        """查询多行。"""
        with self.connection() as connection:
            try:
                return list(connection.execute(sql, parameters).fetchall())
            except sqlite3.Error as exc:
                raise StorageError("数据库查询失败", details={"error": str(exc)}) from exc

    def query_one(self, sql: str, parameters: Sequence[Any] = ()) -> sqlite3.Row | None:
        """查询单行。"""
        with self.connection() as connection:
            try:
                return connection.execute(sql, parameters).fetchone()
            except sqlite3.Error as exc:
                raise StorageError("数据库查询失败", details={"error": str(exc)}) from exc


__all__ = ["Database"]
