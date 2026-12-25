"""站内消息通知模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.core.exceptions import ValidationError
from app.utils.time_utils import ensure_utc, utc_now


@dataclass(frozen=True, slots=True)
class Notification:
    """发给单个用户的一条可持久化站内通知。"""

    recipient_id: int
    title: str
    message: str
    kind: str = "claim"
    related_claim_id: int | None = None
    is_read: bool = False
    id: int | None = None
    created_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.recipient_id <= 0:
            raise ValidationError("通知接收用户编号必须为正整数")
        title = self.title.strip()
        message = self.message.strip()
        if not title or len(title) > 100:
            raise ValidationError("通知标题需为 1 到 100 个字符")
        if not message or len(message) > 2000:
            raise ValidationError("通知内容需为 1 到 2000 个字符")
        if not self.kind.strip() or len(self.kind) > 40:
            raise ValidationError("通知类型需为 1 到 40 个字符")
        if self.related_claim_id is not None and self.related_claim_id <= 0:
            raise ValidationError("关联认领编号必须为正整数")
        object.__setattr__(self, "title", title)
        object.__setattr__(self, "message", message)
        object.__setattr__(self, "kind", self.kind.strip())
        object.__setattr__(self, "created_at", ensure_utc(self.created_at))


__all__ = ["Notification"]
