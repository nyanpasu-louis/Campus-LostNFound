"""SQLite 在线备份与恢复。

数据库设计文档明确要求：备份必须使用 SQLite 在线备份 API（或 ``VACUUM INTO``），
禁止在写入过程中直接复制 ``.db`` 文件。本模块把这类底层细节收敛在存储层，
业务层（:class:`app.services.admin_service.AdminService`）只负责权限与日志。

安全策略：

- 备份先写入临时文件，``PRAGMA integrity_check`` 通过后再原子替换目标文件；
- 恢复前自动备份当前数据库，恢复后再次校验；
- 只接受 schema 版本与当前代码一致的备份，避免把旧结构数据写回。
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from app.core.exceptions import ConflictError, NotFoundError, StorageError, ValidationError
from app.storage.db_initializer import SCHEMA_VERSION
from app.utils.time_utils import utc_now

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database

#: 恢复前校验备份时必须存在的业务表。
REQUIRED_TABLES: frozenset[str] = frozenset(
    {
        "schema_meta",
        "users",
        "lost_items",
        "found_items",
        "claims",
        "notifications",
        "operation_logs",
    }
)


def default_backup_name(
    *,
    prefix: str = "campus_lost_found",
    now: datetime | None = None,
) -> str:
    """生成带 UTC 时间戳（含微秒）的备份文件名，避免同一秒内覆盖。"""
    moment = now or utc_now()
    return f"{prefix}_{moment.strftime('%Y%m%dT%H%M%S_%fZ')}.db"


def create_backup(database: Database, destination: str | Path) -> Path:
    """在线备份数据库到 ``destination``，返回实际写入的文件路径。

    :raises NotFoundError: 当前数据库文件不存在。
    :raises StorageError: 备份或完整性校验失败。
    """
    if not database.exists():
        raise NotFoundError(f"数据库文件不存在：{database.path}")

    target = Path(destination)
    if database.exists() and target.resolve() == database.path.resolve():
        raise ValidationError("备份目标不能是当前正在使用的数据库文件")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise StorageError(f"无法创建备份目录：{target.parent}") from exc

    temporary = target.with_name(f".{target.name}.{uuid4().hex[:8]}.tmp")
    try:
        source_connection = sqlite3.connect(database.path)
        try:
            target_connection = sqlite3.connect(temporary)
            try:
                with target_connection:
                    source_connection.backup(target_connection)
                _check_integrity(target_connection)
            finally:
                target_connection.close()
        finally:
            source_connection.close()
        os.replace(temporary, target)
    except sqlite3.Error as exc:
        raise StorageError(
            "数据库备份失败",
            details={"error": str(exc), "destination": str(target)},
        ) from exc
    except OSError as exc:
        raise StorageError(
            "备份文件写入失败",
            details={"error": str(exc), "destination": str(target)},
        ) from exc
    finally:
        temporary.unlink(missing_ok=True)
    return target


def validate_backup(path: str | Path, *, readonly: bool = True) -> str:
    """校验备份文件完整性与 schema 版本，返回版本号。

    :param readonly: 是否以只读方式打开；校验当前数据库时传 ``False``，
        避免 WAL 文件尚未合并导致只读连接无法打开。
    :raises NotFoundError: 文件不存在。
    :raises StorageError: 文件损坏、不是 SQLite 数据库或缺少业务表。
    :raises ConflictError: schema 版本与当前代码不一致。
    """
    source = Path(path)
    if not source.is_file():
        raise NotFoundError(f"备份文件不存在：{source}")

    version_row: sqlite3.Row | tuple[object, ...] | None = None
    try:
        connection = _connect_readonly(source) if readonly else sqlite3.connect(source)
        try:
            _check_integrity(connection)
            table_rows = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
            tables = {str(row[0]) for row in table_rows}
            missing = REQUIRED_TABLES - tables
            if missing:
                raise StorageError(
                    "备份文件缺少必要的数据表",
                    details={"missing": sorted(missing)},
                )
            version_row = connection.execute(
                "SELECT value FROM schema_meta WHERE key = 'schema_version'"
            ).fetchone()
        finally:
            connection.close()
    except sqlite3.Error as exc:
        raise StorageError(
            f"备份文件无法读取或已损坏：{source}",
            details={"error": str(exc)},
        ) from exc

    version = None if version_row is None else str(version_row[0])
    if version != SCHEMA_VERSION:
        raise ConflictError(
            f"备份 schema 版本不匹配：备份为 {version or '未知'}，当前为 {SCHEMA_VERSION}",
            details={"backup_version": version, "current_version": SCHEMA_VERSION},
        )
    return version


def restore_backup(
    database: Database,
    source: str | Path,
    *,
    auto_backup_dir: str | Path | None = None,
) -> Path | None:
    """用备份覆盖当前数据库，返回恢复前的自动备份路径。

    恢复前会先备份当前数据库；若当前数据库不存在，则跳过自动备份。
    """
    backup_source = Path(source)
    if not backup_source.is_file():
        raise NotFoundError(f"备份文件不存在：{backup_source}")
    if database.exists() and backup_source.resolve() == database.path.resolve():
        raise ValidationError("不能用当前数据库文件恢复自身")

    validate_backup(backup_source)

    auto_backup_path: Path | None = None
    if database.exists():
        directory = (
            Path(auto_backup_dir)
            if auto_backup_dir is not None
            else database.path.parent / "backups"
        )
        auto_backup_path = create_backup(
            database,
            directory / f"before_restore_{utc_now().strftime('%Y%m%dT%H%M%S_%fZ')}.db",
        )

    try:
        source_connection = sqlite3.connect(backup_source)
        try:
            target_connection = sqlite3.connect(database.path)
            try:
                with target_connection:
                    source_connection.backup(target_connection)
            finally:
                target_connection.close()
        finally:
            source_connection.close()
    except sqlite3.Error as exc:
        raise StorageError(
            "数据库恢复失败",
            details={"error": str(exc), "source": str(backup_source)},
        ) from exc
    except OSError as exc:
        raise StorageError(
            "数据库恢复失败",
            details={"error": str(exc), "source": str(backup_source)},
        ) from exc

    validate_backup(database.path, readonly=False)
    return auto_backup_path


def _connect_readonly(path: Path) -> sqlite3.Connection:
    """以只读 URI 打开数据库，避免校验过程修改备份文件。"""
    # 用文件 URI 转义路径中的空格和井号，避免 SQLite 将它们误读为 URI 语法。
    uri = f"{path.resolve().as_uri()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def _check_integrity(connection: sqlite3.Connection) -> None:
    """执行 ``PRAGMA integrity_check``，失败时抛出 :class:`StorageError`。"""
    row = connection.execute("PRAGMA integrity_check").fetchone()
    result = "" if row is None else str(row[0])
    if result.lower() != "ok":
        raise StorageError(
            "数据库完整性校验失败",
            details={"result": result},
        )


__all__ = [
    "REQUIRED_TABLES",
    "create_backup",
    "default_backup_name",
    "restore_backup",
    "validate_backup",
]
