"""SQLite 连接管理。

设计要点：

- 默认每次操作使用独立连接，避免 SQLite 连接跨线程使用导致的问题；
- 进入 :meth:`Database.transaction` 后，同一线程/上下文内的仓储操作自动复用
  该事务连接（``ContextVar``），因此服务层的多步写入可以整体提交或回滚；
- 统一开启外键、WAL 与忙等待超时，缓解 macOS / Windows 下的文件锁差异；
- 所有底层 ``sqlite3.Error`` 都转换为 :class:`StorageError`，避免泄漏实现细节。

事务并发约定：

- 事务使用 ``BEGIN IMMEDIATE``，会在开始时取得写锁，多个写事务串行执行；
- 因此“先查询状态、再写入”的业务判断在事务内不会被其他写事务插入；
- 嵌套调用 :meth:`transaction` 使用 ``SAVEPOINT``，内层失败只回滚内层。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from typing import Any
from uuid import uuid4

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
        # 同一上下文中的仓储调用复用事务连接，由最外层事务负责提交。
        self._active_connection: ContextVar[sqlite3.Connection | None] = ContextVar(
            f"campus_lost_found_active_connection_{id(self)}",
            default=None,
        )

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
            # 先设置忙等待，再切换 WAL，避免并发连接在 PRAGMA 阶段直接报锁。
            connection.execute(f"PRAGMA busy_timeout = {int(self._timeout * 1000)}")
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA foreign_keys = ON")
        except (sqlite3.Error, OSError) as exc:
            raise StorageError(
                f"无法连接数据库：{self._path}",
                details={"error": str(exc)},
            ) from exc
        return connection

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """自动关闭连接的上下文管理器。

        如果当前上下文已经处于事务中，则复用事务连接，且不在这里关闭。
        """
        active = self._active_connection.get()
        if active is not None:
            yield active
            return

        connection = self.connect()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """显式事务；发生异常时回滚并重新抛出。

        事务内通过 :meth:`execute` / :meth:`query_*` 发起的仓储操作会复用同一个
        连接，直到最外层事务提交。嵌套事务使用 SAVEPOINT，只回滚内层。
        """
        active = self._active_connection.get()
        if active is not None:
            savepoint = f"sp_{uuid4().hex}"
            try:
                active.execute(f"SAVEPOINT {savepoint}")
            except sqlite3.Error as exc:
                raise StorageError(
                    "无法创建事务保存点",
                    details={"error": str(exc)},
                ) from exc
            try:
                yield active
            except BaseException:
                with suppress(sqlite3.Error):
                    # SQLite 回滚到保存点后仍保留该保存点，随后需要显式释放。
                    active.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                    active.execute(f"RELEASE SAVEPOINT {savepoint}")
                raise
            else:
                try:
                    active.execute(f"RELEASE SAVEPOINT {savepoint}")
                except sqlite3.Error as exc:
                    raise StorageError(
                        "提交内层事务失败",
                        details={"error": str(exc)},
                    ) from exc
            return

        connection = self.connect()
        token = self._active_connection.set(connection)
        try:
            try:
                connection.execute("BEGIN IMMEDIATE")
            except sqlite3.Error as exc:
                raise StorageError(
                    "无法开启数据库事务",
                    details={"error": str(exc)},
                ) from exc
            yield connection
            try:
                connection.commit()
            except sqlite3.Error as exc:
                raise StorageError(
                    "提交数据库事务失败",
                    details={"error": str(exc)},
                ) from exc
        except BaseException:
            with suppress(sqlite3.Error):
                connection.rollback()
            raise
        finally:
            self._active_connection.reset(token)
            connection.close()

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> int:
        """执行写操作，返回受影响行数。

        在事务内只执行、不提交，由最外层事务统一提交或回滚。
        """
        active = self._active_connection.get()
        if active is not None:
            return self._execute_active(active, sql, parameters)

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
        """执行 INSERT 并返回新记录主键；事务内由最外层统一提交。"""
        active = self._active_connection.get()
        if active is not None:
            cursor = self._execute_active(active, sql, parameters, return_cursor=True)
            if cursor.lastrowid is None:  # pragma: no cover - sqlite 正常返回主键
                raise StorageError("插入记录后未获得主键")
            return int(cursor.lastrowid)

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
        """查询多行；事务内复用事务连接。"""
        active = self._active_connection.get()
        if active is not None:
            return self._query_active(active, sql, parameters, many=True)
        with self.connection() as connection:
            try:
                return list(connection.execute(sql, parameters).fetchall())
            except sqlite3.Error as exc:
                raise StorageError("数据库查询失败", details={"error": str(exc)}) from exc

    def query_one(self, sql: str, parameters: Sequence[Any] = ()) -> sqlite3.Row | None:
        """查询单行；事务内复用事务连接。"""
        active = self._active_connection.get()
        if active is not None:
            return self._query_active(active, sql, parameters, many=False)
        with self.connection() as connection:
            try:
                return connection.execute(sql, parameters).fetchone()
            except sqlite3.Error as exc:
                raise StorageError("数据库查询失败", details={"error": str(exc)}) from exc

    @staticmethod
    def _execute_active(
        connection: sqlite3.Connection,
        sql: str,
        parameters: Sequence[Any],
        *,
        return_cursor: bool = False,
    ) -> Any:
        """在事务连接上执行写操作，不提交。"""
        try:
            cursor = connection.execute(sql, parameters)
        except sqlite3.Error as exc:
            raise StorageError(
                "数据库写入失败",
                details={"error": str(exc)},
            ) from exc
        return cursor if return_cursor else cursor.rowcount

    @staticmethod
    def _query_active(
        connection: sqlite3.Connection,
        sql: str,
        parameters: Sequence[Any],
        *,
        many: bool,
    ) -> Any:
        """在事务连接上执行查询。"""
        try:
            cursor = connection.execute(sql, parameters)
            return list(cursor.fetchall()) if many else cursor.fetchone()
        except sqlite3.Error as exc:
            raise StorageError("数据库查询失败", details={"error": str(exc)}) from exc


__all__ = ["Database"]
