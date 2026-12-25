"""数据仓储集合。

职责边界：
- 所有 SQL 只允许出现在本包内；
- 仓储只做数据映射与简单查询，不实现权限判断与业务状态流转；
- 返回值为 :mod:`app.models` 中的模型对象，避免向上层泄漏 ``sqlite3.Row``。
"""

from __future__ import annotations

from app.storage.repositories.claim_repository import ClaimRepository
from app.storage.repositories.found_repository import FoundItemRepository
from app.storage.repositories.log_repository import LogRepository
from app.storage.repositories.lost_repository import LostItemRepository
from app.storage.repositories.matching_repository import MatchingResultRepository
from app.storage.repositories.notification_repository import NotificationRepository
from app.storage.repositories.user_repository import UserRepository

__all__ = [
    "ClaimRepository",
    "FoundItemRepository",
    "LogRepository",
    "LostItemRepository",
    "MatchingResultRepository",
    "NotificationRepository",
    "UserRepository",
]
