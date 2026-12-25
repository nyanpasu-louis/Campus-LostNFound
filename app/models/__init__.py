"""领域模型（共享内核）。

所有层都可以依赖本包，但本包不得依赖业务服务、存储、AI、API 或 UI 模块。
模型只表达数据结构与不变量，不承担数据库访问或业务编排职责。
"""

from __future__ import annotations

from app.models.ai_task import AITask, AITaskStatus, AITaskType
from app.models.claim import Claim, ClaimStatus
from app.models.description import DescriptionSource, StructuredDescription
from app.models.found_item import FoundItem, FoundItemStatus
from app.models.lost_item import LostItem, LostItemStatus
from app.models.matching import (
    MatchCandidate,
    MatchQuery,
    MatchResult,
    ScoreBreakdown,
)
from app.models.notification import Notification
from app.models.operation_log import OperationLog
from app.models.user import User, UserRole, UserSession

__all__ = [
    "AITask",
    "AITaskStatus",
    "AITaskType",
    "Claim",
    "ClaimStatus",
    "DescriptionSource",
    "FoundItem",
    "FoundItemStatus",
    "LostItem",
    "LostItemStatus",
    "MatchCandidate",
    "MatchQuery",
    "MatchResult",
    "OperationLog",
    "Notification",
    "ScoreBreakdown",
    "StructuredDescription",
    "User",
    "UserRole",
    "UserSession",
]
