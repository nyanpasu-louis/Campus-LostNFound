"""认领申请模型。

认领状态机（关键业务约定）：

    PENDING_REVIEW --同意--> APPROVED --实际交还--> COMPLETED
           |                    |
           +---拒绝--> REJECTED +---取消--> CANCELLED

``APPROVED`` 表示拾得者或管理员同意认领，**不等于**物品已经交还；
只有 ``COMPLETED`` 表示实际交还完成并正式结案。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from app.core.exceptions import ValidationError
from app.core.validators import validate_description, validate_optional_text
from app.utils.time_utils import ensure_utc, utc_now


class ClaimStatus(StrEnum):
    """认领申请状态。"""

    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class Claim:
    """失主针对某条招领记录提交的认领申请。"""

    lost_item_id: int
    found_item_id: int
    claimant_id: int
    message: str = ""
    status: ClaimStatus = ClaimStatus.PENDING_REVIEW
    review_note: str | None = None
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    completed_at: datetime | None = None
    id: int | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if min(self.lost_item_id, self.found_item_id, self.claimant_id) <= 0:
            raise ValidationError("认领申请必须关联有效的寻物、招领记录与用户")
        self.message = validate_description(
            self.message,
            field="认领说明",
            max_length=1000,
            allow_empty=True,
        )
        self.review_note = validate_optional_text(
            self.review_note,
            field="审核备注",
            max_length=500,
        )
        if isinstance(self.status, str) and not isinstance(self.status, ClaimStatus):
            self.status = ClaimStatus(self.status)
        for name in ("reviewed_at", "completed_at"):
            value = getattr(self, name)
            if value is not None:
                setattr(self, name, ensure_utc(value))
        self.created_at = ensure_utc(self.created_at)
        self.updated_at = ensure_utc(self.updated_at)

    def touch(self) -> None:
        self.updated_at = utc_now()


__all__ = ["Claim", "ClaimStatus"]
