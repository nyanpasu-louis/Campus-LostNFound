"""操作日志模型。

管理员操作、认领审核、状态变更等关键动作都应写入操作日志，用于审计追溯。
日志中不得保存密码、API Key 或完整联系方式等敏感信息。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.utils.time_utils import ensure_utc, utc_now


@dataclass(frozen=True, slots=True)
class OperationLog:
    """一条操作日志。"""

    action: str
    actor_id: int | None = None
    target_type: str | None = None
    target_id: int | None = None
    detail: dict[str, Any] = field(default_factory=dict)
    id: int | None = None
    created_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if not self.action.strip():
            raise ValueError("action 不能为空")
        object.__setattr__(self, "created_at", ensure_utc(self.created_at))


__all__ = ["OperationLog"]
