"""综合排序。

把模型归一化相似度、类别、时间、地点评分按配置权重融合为业务排序分数。
融合结果仅用于排序与展示，不得称为“相同概率”。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.models.matching import MatchCandidate, ScoreBreakdown

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import MatchingWeights


class CandidateRanker:
    """候选融合排序接口骨架。"""

    def __init__(
        self,
        weights: MatchingWeights,
        *,
        low_confidence_threshold: float,
    ) -> None:
        self._weights = weights
        self._low_confidence_threshold = low_confidence_threshold

    def final_score(self, breakdown: ScoreBreakdown) -> float:
        """计算加权融合分数。

        TODO(成员2)：权重总和为 0 时的回退策略需要明确并写入测试。
        """
        raise NotImplementedError("TODO(成员2)：实现加权融合")

    def rank(
        self,
        candidates: Sequence[MatchCandidate],
        *,
        limit: int,
    ) -> list[MatchCandidate]:
        """按 ``final_score`` 降序排序并截断。

        TODO(成员2)：分数相同时使用稳定排序，避免结果抖动。
        """
        raise NotImplementedError("TODO(成员2)：实现候选排序")


__all__ = ["CandidateRanker"]
