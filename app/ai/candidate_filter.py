"""候选记录筛选。

注意：本模块只接收调用方传入的候选集合，不访问数据库。这样可以保证
AI 层与存储层解耦，并方便离线评估。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from app.models.found_item import FoundItem, FoundItemStatus

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import MatchingConfig


class CandidateFilter:
    """按状态、时间窗口和类别优先级筛选候选招领记录。"""

    def __init__(self, config: MatchingConfig) -> None:
        self._config = config

    @property
    def candidate_limit(self) -> int:
        return self._config.candidate_limit

    @property
    def time_window_hours(self) -> float:
        return self._config.time_window_hours

    def filter(
        self,
        *,
        category: str | None,
        location: str | None,
        lost_at: datetime | None,
        candidates: Sequence[FoundItem],
        limit: int | None = None,
    ) -> list[FoundItem]:
        """先排除非开放/时间窗外记录，再将类别相同者优先送去精排。

        地点不在这里硬过滤：地点描述可能不完整，留给分层地点评分。
        缺少任一侧时间时保留候选，并在最终评分时跳过时间分。
        """
        effective_limit = self._config.candidate_limit if limit is None else limit
        if effective_limit < 1:
            raise ValueError("limit 必须大于 0")

        eligible: list[tuple[int, FoundItem]] = []
        for index, candidate in enumerate(candidates):
            if candidate.status is not FoundItemStatus.AVAILABLE:
                continue
            if not self.is_within_time_window(
                lost_at=lost_at,
                found_at=candidate.found_at,
            ):
                continue
            eligible.append((index, candidate))

        def sort_key(entry: tuple[int, FoundItem]) -> tuple[int, float, int, int]:
            index, candidate = entry
            same_category = bool(
                category
                and candidate.category
                and category.strip().casefold() == candidate.category.strip().casefold()
            )
            time_delta = (
                abs((lost_at - candidate.found_at).total_seconds())
                if lost_at is not None and candidate.found_at is not None
                else float("inf")
            )
            return (
                0 if same_category else 1,
                time_delta,
                candidate.id if candidate.id is not None else index,
                index,
            )

        eligible.sort(key=sort_key)
        return [candidate for _, candidate in eligible[:effective_limit]]

    def is_within_time_window(
        self,
        *,
        lost_at: datetime | None,
        found_at: datetime | None,
    ) -> bool:
        """判断两条记录是否处于双向时间窗内；缺少时间时不做过滤。"""
        if lost_at is None or found_at is None:
            return True
        delta_hours = abs((lost_at - found_at).total_seconds()) / 3600.0
        return delta_hours <= self._config.time_window_hours


__all__ = ["CandidateFilter"]
