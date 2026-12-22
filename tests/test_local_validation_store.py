"""Persistent local records for the matching workbench."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from app.core.exceptions import ValidationError
from app.storage.local_validation_store import LocalValidationStore

FIXTURES = Path(__file__).parent / "fixtures" / "matching"
LOCAL_TZ = timezone(timedelta(hours=8))


def _store(tmp_path: Path) -> LocalValidationStore:
    return LocalValidationStore(
        tmp_path / "local_validation" / "records.db",
        tmp_path / "local_validation" / "images",
    )


def test_existing_archive_preserves_unattributed_records(tmp_path):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as db:
        db.execute(
            """CREATE TABLE local_validation_found_records (
               id INTEGER PRIMARY KEY, display_id TEXT, title TEXT, description TEXT,
               image_name TEXT, found_at TEXT, location TEXT, created_at TEXT)"""
        )
        db.execute(
            """INSERT INTO local_validation_found_records VALUES
               (7, 'OLD', '伞', '黑色长柄伞', 'umbrella.jpg',
                '2026-12-10T09:00:00+08:00', '图书馆', '2026-12-10T09:00:00+08:00')"""
        )
    db.close()
    for _ in range(2):
        store = LocalValidationStore(path, tmp_path / "images")
        record = store.get_record(7)
        assert record.title == "伞"
        assert record.finder_id is None


def test_seeded_and_published_records_persist_after_reopen(tmp_path: Path) -> None:
    source = FIXTURES / "umbrella.jpg"
    store = _store(tmp_path)
    seeded = store.seed_if_empty([
        {
            "id": "OBJ-SEED",
            "source_note": "黑色雨伞",
            "found_text": "黑色长柄雨伞，弯曲手柄",
            "found_at": "2026-12-10T09:00:00+08:00",
            "found_location": "西土城路校区教三楼",
            "found_image_path": str(source),
        }
    ])

    assert len(seeded) == 1
    assert seeded[0].display_id == "OBJ-SEED"
    assert seeded[0].image_path.is_file()
    assert seeded[0].image_path != source.resolve()

    created = store.add_record(
        title="蓝色帆布笔袋",
        description="蓝色长方形帆布笔袋，拉链为白色",
        image_path=FIXTURES / "exercise_books.jpg",
        found_at=datetime(2026, 12, 11, 14, 0, tzinfo=LOCAL_TZ),
        location="沙河校区教学实验综合楼北楼三层305室",
    )
    assert created.display_id.startswith("NEW-")

    reopened = _store(tmp_path)
    records = reopened.list_records()
    assert [record.display_id for record in records] == ["OBJ-SEED", created.display_id]
    assert records[1].title == "蓝色帆布笔袋"
    assert records[1].description.startswith("蓝色长方形")
    assert records[1].location.endswith("305室")
    assert records[1].found_at == datetime(2026, 12, 11, 14, 0, tzinfo=LOCAL_TZ)
    assert records[1].image_path.is_file()


def test_seed_keeps_existing_published_records(tmp_path: Path) -> None:
    store = _store(tmp_path)
    original = store.seed_if_empty([
        {
            "id": "OBJ-SEED",
            "source_note": "练习本",
            "found_text": "蓝色封面的练习本",
            "found_at": "2026-12-10T09:00:00+08:00",
            "found_location": "沙河校区图书馆",
            "found_image_path": str(FIXTURES / "exercise_books.jpg"),
        }
    ])

    restored = store.seed_if_empty([
        {
            "id": "OBJ-OTHER",
            "source_note": "雨伞",
            "found_text": "黑色长柄雨伞",
            "found_at": "2026-12-10T09:00:00+08:00",
            "found_location": "西土城路校区教一楼",
            "found_image_path": str(FIXTURES / "umbrella.jpg"),
        }
    ])

    assert [record.id for record in restored] == [original[0].id]
    assert [record.title for record in restored] == ["练习本"]


def test_publish_requires_description_and_location(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(ValidationError, match="描述"):
        store.add_record(
            title="水杯",
            description="  ",
            image_path=FIXTURES / "thermos.jpg",
            found_at=datetime(2026, 12, 11, 14, 0, tzinfo=LOCAL_TZ),
            location="图书馆",
        )
