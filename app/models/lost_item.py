"""寻物信息模型。"""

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


class LostItemStatus(StrEnum):
    """寻物信息状态。"""

    OPEN = "open"
    MATCHED = "matched"
    CLAIM_PENDING = "claim_pending"
    CLOSED = "closed"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class LostItem:
    """失主发布的寻物记录。

    ``raw_description`` 与 ``structured_description`` 必须分开保存：
    前者是用户原始输入，后者是待确认的辅助结构化字段。
    """

    owner_id: int
    title: str
    raw_description: str
    structured_description: StructuredDescription | None = None
    category: str | None = None
    location: str | None = None
    lost_at: datetime | None = None
    image_paths: tuple[str, ...] = ()
    status: LostItemStatus = LostItemStatus.OPEN
    id: int | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.owner_id <= 0:
            raise ValidationError("寻物记录必须关联有效用户")
        self.title = validate_description(self.title, field="标题", max_length=100)
        self.raw_description = validate_description(
            self.raw_description,
            field="描述",
            allow_empty=bool(self.image_paths),
        )
        self.category = validate_optional_text(self.category, field="物品类别")
        self.location = validate_optional_text(self.location, field="地点")
        if isinstance(self.status, str) and not isinstance(self.status, LostItemStatus):
            self.status = LostItemStatus(self.status)
        if self.lost_at is not None:
            self.lost_at = ensure_utc(self.lost_at)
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


__all__ = ["LostItem", "LostItemStatus"]
