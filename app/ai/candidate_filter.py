"""候选记录筛选。

注意：本模块只接收调用方传入的候选集合，不访问数据库。这样可以保证
AI 层与存储层解耦，并方便离线评估。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import MatchingConfig
    from app.models.found_item import FoundItem


class CandidateFilter:
    """按类别、时间窗口与数量限制筛选候选招领记录。"""

    def __init__(self, config: MatchingConfig) -> None:
        self._config = config

    def filter(
        self,
        *,
        category: str | None,
        location: str | None,
        lost_at: datetime | None,
        candidates: Sequence[FoundItem],
    ) -> list[FoundItem]:
        """筛选候选记录。

        TODO(成员2)：
        1. 优先保留类别相同的候选；
        2. 按 ``time_window_hours`` 排除时间跨度过大的记录；
        3. 地点信息只作为排序依据，不应硬性排除（地点描述往往不精确）；
        4. 限制最多 ``candidate_limit`` 条，且保持稳定顺序。
        """
        raise NotImplementedError("TODO(成员2)：实现候选筛选")

    def is_within_time_window(
        self,
        *,
        lost_at: datetime | None,
        found_at: datetime | None,
    ) -> bool:
        """判断两条记录是否处于配置的时间窗口内。TODO(成员2)。"""
        raise NotImplementedError("TODO(成员2)：实现时间窗口判断")


__all__ = ["CandidateFilter"]
