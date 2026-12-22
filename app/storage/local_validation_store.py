"""SQLite-backed record store for the local matching workbench.

Records and copied photos live under the configured
local data directory and remain available after the application is restarted.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from app.ai.image_processor import ImageProcessor
from app.core.exceptions import FileStorageError, ValidationError
from app.core.validators import validate_description, validate_optional_text
from app.storage.database import Database


@dataclass(frozen=True, slots=True)
class LocalFoundRecord:
    """One persisted image-plus-text found record for local validation."""

    id: int
    display_id: str
    title: str
    description: str
    image_path: Path
    found_at: datetime
    location: str
    finder_id: int | None = None


class LocalValidationStore:
    """Persist found records and their photos for the desktop prototype."""

    def __init__(
        self,
        database_path: str | Path,
        images_dir: str | Path,
        *,
        allowed_formats: tuple[str, ...] = ("jpg", "jpeg", "png", "webp"),
        max_size_mb: float = 10.0,
    ) -> None:
        self._database = Database(database_path)
        self._images_dir = Path(images_dir).expanduser().resolve()
        self._images_dir.mkdir(parents=True, exist_ok=True)
        self._image_processor = ImageProcessor(
            allowed_formats=allowed_formats,
            max_size_mb=max_size_mb,
        )
        self._database.execute(
            """
            CREATE TABLE IF NOT EXISTS local_validation_found_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                display_id TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                image_name TEXT NOT NULL,
                found_at TEXT NOT NULL,
                location TEXT NOT NULL,
                created_at TEXT NOT NULL,
                finder_id INTEGER
            )
            """
        )
        # Existing workbench archives and samples have no known publisher.
        with self._database.transaction() as db:
            columns = db.execute("PRAGMA table_info(local_validation_found_records)")
            if "finder_id" not in {row["name"] for row in columns}:
                db.execute(
                    "ALTER TABLE local_validation_found_records ADD COLUMN finder_id INTEGER"
                )

    @property
    def database_path(self) -> Path:
        return self._database.path

    @property
    def images_dir(self) -> Path:
        return self._images_dir

    def list_records(self) -> list[LocalFoundRecord]:
        rows = self._database.query_all(
            """
            SELECT id, display_id, title, description, image_name, found_at, location, finder_id
            FROM local_validation_found_records
            ORDER BY id
            """
        )
        return [self._from_row(row) for row in rows]

    def seed_if_empty(self, items: list[dict]) -> list[LocalFoundRecord]:
        """Copy the provided validation set into the store on first launch."""
        row = self._database.query_one(
            "SELECT COUNT(*) AS count FROM local_validation_found_records"
        )
        if row is not None and int(row["count"]) > 0:
            return self.list_records()

        copied: list[Path] = []
        try:
            with self._database.transaction() as connection:
                for item in items:
                    image_path = self._copy_image(item["found_image_path"])
                    copied.append(image_path)
                    found_at = datetime.fromisoformat(str(item["found_at"]))
                    self._insert_record(
                        connection,
                        display_id=str(item["id"]),
                        title=str(item["source_note"]),
                        description=str(item["found_text"]),
                        image_path=image_path,
                        found_at=found_at,
                        location=str(item["found_location"]),
                    )
        except Exception:
            for image_path in copied:
                image_path.unlink(missing_ok=True)
            raise
        return self.list_records()

    def add_record(
        self,
        *,
        title: str,
        description: str,
        image_path: str | Path,
        found_at: datetime,
        location: str,
        finder_id: int | None = None,
    ) -> LocalFoundRecord:
        title = validate_description(title, field="物品名称", max_length=100)
        description = validate_description(description, field="物品描述")
        location = validate_optional_text(location, field="拾得地点")
        if not location:
            raise ValidationError("请选择拾得地点。")
        if found_at.tzinfo is None:
            raise ValidationError("拾得时间需要包含时区信息。")

        copied_image = self._copy_image(image_path)
        try:
            display_id = f"NEW-{uuid4().hex[:10].upper()}"
            record_id = self._database.execute_insert(
                """
                INSERT INTO local_validation_found_records
                    (display_id, title, description, image_name, found_at, location,
                     created_at, finder_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    display_id,
                    title,
                    description,
                    copied_image.name,
                    found_at.isoformat(),
                    location,
                    datetime.now().astimezone().isoformat(),
                    finder_id,
                ),
            )
        except Exception:
            copied_image.unlink(missing_ok=True)
            raise
        record = self.get_record(record_id)
        if record is None:  # pragma: no cover - SQLite returns inserted rows
            raise RuntimeError("保存拾得记录后无法重新读取")
        return record

    def get_record(self, record_id: int) -> LocalFoundRecord | None:
        row = self._database.query_one(
            """
            SELECT id, display_id, title, description, image_name, found_at, location, finder_id
            FROM local_validation_found_records
            WHERE id = ?
            """,
            (record_id,),
        )
        return self._from_row(row) if row is not None else None

    def _copy_image(self, source: str | Path) -> Path:
        source_path = self._image_processor.validate(source)
        self._image_processor.load(source_path)
        destination = self._images_dir / f"{uuid4().hex}{source_path.suffix.lower()}"
        try:
            shutil.copyfile(source_path, destination)
        except OSError as exc:
            destination.unlink(missing_ok=True)
            raise FileStorageError(f"无法保存图片：{source_path.name}") from exc
        return destination

    def _insert_record(
        self,
        connection,
        *,
        display_id: str,
        title: str,
        description: str,
        image_path: Path,
        found_at: datetime,
        location: str,
    ) -> None:
        if not title.strip() or not description.strip() or not location.strip():
            raise ValidationError("样本记录需要名称、描述和地点。")
        connection.execute(
            """
            INSERT INTO local_validation_found_records
                (display_id, title, description, image_name, found_at, location, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                display_id,
                title.strip(),
                description.strip(),
                image_path.name,
                found_at.isoformat(),
                location.strip(),
                datetime.now().astimezone().isoformat(),
            ),
        )

    def _from_row(self, row) -> LocalFoundRecord:
        image_path = (self._images_dir / str(row["image_name"])).resolve()
        if image_path.parent != self._images_dir:
            raise FileStorageError("数据库中的样本图片路径无效。")
        return LocalFoundRecord(
            id=int(row["id"]),
            display_id=str(row["display_id"]),
            title=str(row["title"]),
            description=str(row["description"]),
            image_path=image_path,
            found_at=datetime.fromisoformat(str(row["found_at"])),
            location=str(row["location"]),
            finder_id=row["finder_id"],
        )


__all__ = ["LocalFoundRecord", "LocalValidationStore"]
