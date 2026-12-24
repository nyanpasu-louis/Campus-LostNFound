"""数据存储层：SQLite 数据库与本地文件管理。

本层负责持久化，不包含业务规则，也不依赖 UI、AI 或 API 模块。
"""

from __future__ import annotations

from app.storage.backup import (
    create_backup,
    default_backup_name,
    restore_backup,
    validate_backup,
)
from app.storage.database import Database
from app.storage.db_initializer import (
    SCHEMA_STATEMENTS,
    SCHEMA_VERSION,
    get_schema_version,
    initialize_database,
    list_tables,
)
from app.storage.file_storage import ImageStorage

__all__ = [
    "Database",
    "ImageStorage",
    "SCHEMA_STATEMENTS",
    "SCHEMA_VERSION",
    "create_backup",
    "default_backup_name",
    "get_schema_version",
    "initialize_database",
    "list_tables",
    "restore_backup",
    "validate_backup",
]
