"""招领信息模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from app.core.exceptions import ValidationError
from app.core.validators import (
    validate_description,
    validate_optional_text,
)
from app.models.description import StructuredDescription
from app.utils.time_utils import ensure_utc, utc_now


class FoundItemStatus(StrEnum):
    """招领信息状态。"""

    AVAILABLE = "available"
    RESERVED = "reserved"
    RETURNED = "returned"
    CLOSED = "closed"


@dataclass(slots=True)
class FoundItem:
    """拾得者发布的招领记录。"""

    finder_id: int
    title: str
    raw_description: str
    structured_description: StructuredDescription | None = None
    category: str | None = None
    location: str | None = None
    found_at: datetime | None = None
    image_paths: tuple[str, ...] = ()
    status: FoundItemStatus = FoundItemStatus.AVAILABLE
    display_id: str | None = None
    id: int | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.finder_id <= 0:
            raise ValidationError("招领记录必须关联有效用户")
        self.title = validate_description(self.title, field="标题", max_length=100)
        self.raw_description = validate_description(self.raw_description, field="描述")
        self.category = validate_optional_text(self.category, field="物品类别")
        self.location = validate_optional_text(self.location, field="地点")
        self.display_id = validate_optional_text(
            self.display_id,
            field="展示编号",
            max_length=64,
        )
        if isinstance(self.status, str) and not isinstance(self.status, FoundItemStatus):
            self.status = FoundItemStatus(self.status)
        if self.found_at is not None:
            self.found_at = ensure_utc(self.found_at)
        self.created_at = ensure_utc(self.created_at)
        self.updated_at = ensure_utc(self.updated_at)

    @property
    def description(self) -> str:
        fields = self.structured_description
        if fields and not fields.requires_user_confirmation and fields.normalized_description:
            return fields.normalized_description
        return self.raw_description

    def touch(self) -> None:
        self.updated_at = utc_now()


__all__ = ["FoundItem", "FoundItemStatus"]
