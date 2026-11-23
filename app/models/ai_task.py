"""AI 任务记录模型。

用于记录特征提取、匹配、描述整理等耗时任务的执行状态，便于失败重试与审计。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from app.utils.time_utils import ensure_utc, utc_now


class AITaskType(StrEnum):
    """AI 任务类型。"""

    FEATURE_EXTRACTION = "feature_extraction"
    MATCHING = "matching"
    DESCRIPTION_PARSING = "description_parsing"
    EVALUATION = "evaluation"


class AITaskStatus(StrEnum):
    """AI 任务状态。"""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(slots=True)
class AITask:
    """AI 任务记录。``payload`` 只保存非敏感的调度参数。"""

    task_type: AITaskType
    status: AITaskStatus = AITaskStatus.PENDING
    payload: dict[str, Any] = field(default_factory=dict)
    attempt_count: int = 0
    error_message: str | None = None
    id: int | None = None
    created_at: datetime = field(default_factory=utc_now)
    started_at: datetime | None = None
    finished_at: datetime | None = None

    def __post_init__(self) -> None:
        if isinstance(self.task_type, str) and not isinstance(self.task_type, AITaskType):
            self.task_type = AITaskType(self.task_type)
        if isinstance(self.status, str) and not isinstance(self.status, AITaskStatus):
            self.status = AITaskStatus(self.status)
        self.created_at = ensure_utc(self.created_at)
        if self.started_at is not None:
            self.started_at = ensure_utc(self.started_at)
        if self.finished_at is not None:
            self.finished_at = ensure_utc(self.finished_at)

    def mark_running(self) -> None:
        self.status = AITaskStatus.RUNNING
        self.started_at = utc_now()
        self.attempt_count += 1

    def mark_succeeded(self) -> None:
        self.status = AITaskStatus.SUCCEEDED
        self.finished_at = utc_now()
        self.error_message = None

    def mark_failed(self, message: str) -> None:
        self.status = AITaskStatus.FAILED
        self.finished_at = utc_now()
        self.error_message = message


__all__ = ["AITask", "AITaskStatus", "AITaskType"]
