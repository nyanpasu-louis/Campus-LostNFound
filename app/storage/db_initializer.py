"""数据库表结构定义与初始化。

Schema 版本记录在 ``schema_meta`` 表中。后续字段变更必须：
1. 提升 :data:`SCHEMA_VERSION`；
2. 提供兼容旧数据的迁移说明（见 ``docs/DATABASE_DESIGN.md``）；
3. 不在运行时静默删除用户数据。
"""

from __future__ import annotations

import sqlite3

from app.core.exceptions import StorageError
from app.storage.database import Database

SCHEMA_VERSION = "4"

SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS schema_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        display_name TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('user', 'admin')),
        is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS lost_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
        title TEXT NOT NULL,
        raw_description TEXT NOT NULL,
        structured_description_json TEXT,
        category TEXT,
        location TEXT,
        lost_at TEXT,
        image_paths_json TEXT NOT NULL DEFAULT '[]',
        status TEXT NOT NULL CHECK (
            status IN ('open', 'matched', 'claim_pending', 'closed', 'cancelled')
        ),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS found_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        display_id TEXT,
        finder_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
        title TEXT NOT NULL,
        raw_description TEXT NOT NULL,
        structured_description_json TEXT,
        category TEXT,
        location TEXT,
        found_at TEXT,
        image_paths_json TEXT NOT NULL DEFAULT '[]',
        status TEXT NOT NULL CHECK (
            status IN ('available', 'reserved', 'returned', 'closed')
        ),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS claims (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lost_item_id INTEGER NOT NULL REFERENCES lost_items(id) ON DELETE RESTRICT,
        found_item_id INTEGER NOT NULL REFERENCES found_items(id) ON DELETE RESTRICT,
        claimant_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
        status TEXT NOT NULL CHECK (
            status IN ('pending_review', 'approved', 'rejected', 'completed', 'cancelled')
        ),
        message TEXT NOT NULL DEFAULT '',
        review_note TEXT,
        reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
        reviewed_at TEXT,
        completed_at TEXT,
        appeal_status TEXT NOT NULL DEFAULT 'none'
            CHECK (appeal_status IN ('none', 'pending', 'approved', 'rejected')),
        appeal_message TEXT,
        appeal_note TEXT,
        appeal_reviewed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
        appealed_at TEXT,
        appeal_reviewed_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        recipient_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        related_claim_id INTEGER REFERENCES claims(id) ON DELETE SET NULL,
        kind TEXT NOT NULL DEFAULT 'claim',
        title TEXT NOT NULL,
        message TEXT NOT NULL,
        is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS matching_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lost_item_id INTEGER NOT NULL REFERENCES lost_items(id) ON DELETE CASCADE,
        model_name TEXT NOT NULL,
        model_available INTEGER NOT NULL CHECK (model_available IN (0, 1)),
        degraded INTEGER NOT NULL CHECK (degraded IN (0, 1)),
        warnings_json TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS matching_candidates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL REFERENCES matching_runs(id) ON DELETE CASCADE,
        found_item_id INTEGER NOT NULL REFERENCES found_items(id) ON DELETE CASCADE,
        rank_position INTEGER NOT NULL,
        final_score REAL NOT NULL,
        model_similarity REAL,
        normalized_similarity REAL NOT NULL,
        category_score REAL NOT NULL,
        time_score REAL NOT NULL,
        location_score REAL NOT NULL,
        explanation_json TEXT NOT NULL DEFAULT '[]',
        UNIQUE (run_id, found_item_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ai_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_type TEXT NOT NULL CHECK (
            task_type IN ('feature_extraction', 'matching', 'description_parsing', 'evaluation')
        ),
        status TEXT NOT NULL CHECK (
            status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')
        ),
        payload_json TEXT NOT NULL DEFAULT '{}',
        attempt_count INTEGER NOT NULL DEFAULT 0,
        error_message TEXT,
        created_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS operation_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        actor_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
        action TEXT NOT NULL,
        target_type TEXT,
        target_id INTEGER,
        detail_json TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS feature_cache (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cache_key TEXT NOT NULL UNIQUE,
        content_hash TEXT NOT NULL,
        model_name TEXT NOT NULL,
        dimension INTEGER,
        feature_path TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_lost_items_status ON lost_items(status)",
    "CREATE INDEX IF NOT EXISTS idx_lost_items_owner ON lost_items(owner_id)",
    "CREATE INDEX IF NOT EXISTS idx_lost_items_category_time ON lost_items(category, lost_at)",
    "CREATE INDEX IF NOT EXISTS idx_found_items_status ON found_items(status)",
    "CREATE INDEX IF NOT EXISTS idx_found_items_finder ON found_items(finder_id)",
    "CREATE INDEX IF NOT EXISTS idx_found_items_category_time ON found_items(category, found_at)",
    "CREATE INDEX IF NOT EXISTS idx_claims_status ON claims(status)",
    "CREATE INDEX IF NOT EXISTS idx_claims_claimant ON claims(claimant_id)",
    "CREATE INDEX IF NOT EXISTS idx_notifications_inbox "
    "ON notifications(recipient_id, is_read, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_matching_runs_lost ON matching_runs(lost_item_id)",
    "CREATE INDEX IF NOT EXISTS idx_operation_logs_created ON operation_logs(created_at)",
)


def initialize_database(database: Database) -> None:
    """创建缺失的表与索引，并写入 schema 版本；可重复执行。"""
    try:
        with database.transaction() as connection:
            for statement in SCHEMA_STATEMENTS:
                connection.execute(statement)
            # schema 1 -> 2：为原型档案保留展示编号（如 OBJ001 / NEW-XXXX）。
            for table in ("lost_items", "found_items"):
                fields = connection.execute(f"PRAGMA table_info({table})").fetchall()
                if not any(field["name"] == "deleted_at" for field in fields):
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN deleted_at TEXT")
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(found_items)")
            }
            if "display_id" not in columns:
                connection.execute("ALTER TABLE found_items ADD COLUMN display_id TEXT")
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_found_items_display_id "
                "ON found_items(display_id) WHERE display_id IS NOT NULL"
            )
            claim_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(claims)")
            }
            claim_migrations = {
                "appeal_status": (
                    "TEXT NOT NULL DEFAULT 'none' "
                    "CHECK (appeal_status IN ('none', 'pending', 'approved', 'rejected'))"
                ),
                "appeal_message": "TEXT",
                "appeal_note": "TEXT",
                "appeal_reviewed_by": "INTEGER REFERENCES users(id) ON DELETE SET NULL",
                "appealed_at": "TEXT",
                "appeal_reviewed_at": "TEXT",
            }
            for column, definition in claim_migrations.items():
                if column not in claim_columns:
                    connection.execute(f"ALTER TABLE claims ADD COLUMN {column} {definition}")
            matching_run_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(matching_runs)")
            }
            if "warnings_json" not in matching_run_columns:
                connection.execute(
                    "ALTER TABLE matching_runs ADD COLUMN warnings_json "
                    "TEXT NOT NULL DEFAULT '[]'"
                )
            connection.execute(
                "INSERT INTO schema_meta(key, value) VALUES ('schema_version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (SCHEMA_VERSION,),
            )
    except sqlite3.Error as exc:  # pragma: no cover - 由 Database 已包装大部分错误
        raise StorageError("数据库初始化失败", details={"error": str(exc)}) from exc


def get_schema_version(database: Database) -> str | None:
    """读取数据库 schema 版本；未初始化时返回 ``None``。"""
    with database.connection() as connection:
        try:
            row = connection.execute(
                "SELECT value FROM schema_meta WHERE key = 'schema_version'"
            ).fetchone()
        except sqlite3.Error:
            return None
    return str(row["value"]) if row is not None else None


def list_tables(database: Database) -> list[str]:
    """列出业务表名（按名称排序）。"""
    rows = database.query_all(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    return sorted(str(row["name"]) for row in rows)


__all__ = [
    "SCHEMA_STATEMENTS",
    "SCHEMA_VERSION",
    "get_schema_version",
    "initialize_database",
    "list_tables",
]
