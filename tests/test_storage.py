"""数据库初始化与文件存储测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.core.exceptions import FileStorageError
from app.storage.database import Database
from app.storage.db_initializer import (
    SCHEMA_VERSION,
    get_schema_version,
    initialize_database,
    list_tables,
)
from app.storage.file_storage import ImageStorage

EXPECTED_TABLES = {
    "schema_meta",
    "users",
    "lost_items",
    "found_items",
    "claims",
    "matching_runs",
    "matching_candidates",
    "ai_tasks",
    "operation_logs",
    "feature_cache",
}


def test_initialize_creates_all_tables(database: Database) -> None:
    assert set(list_tables(database)) >= EXPECTED_TABLES
    assert get_schema_version(database) == SCHEMA_VERSION


def test_initialize_is_idempotent(database: Database) -> None:
    initialize_database(database)
    assert get_schema_version(database) == SCHEMA_VERSION
    assert set(list_tables(database)) >= EXPECTED_TABLES


def test_foreign_keys_enabled(database: Database) -> None:
    with database.connection() as connection:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_transaction_rollback(tmp_path: Path) -> None:
    database = Database(tmp_path / "rollback.db")
    initialize_database(database)

    with pytest.raises(RuntimeError), database.transaction() as connection:
        connection.execute(
            "INSERT INTO users "
            "(username, password_hash, display_name, role, is_active, created_at, updated_at) "
            "VALUES ('alice', 'hash', 'Alice', 'user', 1, "
            "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
        )
        raise RuntimeError("boom")

    with database.connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_image_storage_blocks_path_traversal(tmp_path: Path) -> None:
    storage = ImageStorage(tmp_path / "images")
    with pytest.raises(FileStorageError):
        storage.absolute_path("../escape.png")


def test_image_storage_validates_format_and_size(tmp_path: Path) -> None:
    storage = ImageStorage(tmp_path / "images", allowed_formats=("png",), max_size_mb=1)

    text_file = tmp_path / "note.txt"
    text_file.write_text("not an image", encoding="utf-8")
    with pytest.raises(FileStorageError):
        storage.validate_source(text_file)

    with pytest.raises(FileStorageError):
        storage.validate_source(tmp_path / "missing.png")

    image_file = tmp_path / "photo.png"
    image_file.write_bytes(b"\x89PNG\r\n\x1a\n")
    assert storage.validate_source(image_file) == image_file.resolve()


def test_next_relative_path_layout(tmp_path: Path) -> None:
    storage = ImageStorage(tmp_path / "images", allowed_formats=("png",))
    relative = storage.next_relative_path(owner_id=3, suffix=".png")
    assert relative.suffix == ".png"
    assert relative.parts[0].isdigit()
    assert relative.name.startswith("u3_")
