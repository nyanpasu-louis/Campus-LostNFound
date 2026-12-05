"""综合排序。

把模型归一化相似度、类别、时间、地点评分按配置权重融合为业务排序分数。
融合结果仅用于排序与展示，不得称为“相同概率”。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from app.ai.modality_fusion import ModalityFusionModel
from app.models.matching import MatchCandidate, ScoreBreakdown

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import MatchingWeights


class CandidateRanker:
    """按当前可用评分项动态归一化权重并稳定排序。"""

    def __init__(
        self,
        weights: MatchingWeights,
        *,
        low_confidence_threshold: float,
        modality_fusion_model: ModalityFusionModel | None = None,
    ) -> None:
        self._weights = weights
        self._low_confidence_threshold = low_confidence_threshold
        self._modality_fusion_model = modality_fusion_model

    def final_score(self, breakdown: ScoreBreakdown) -> float:
        """Blend learned CLIP fusion with available configured context scores."""
        values = self._available_components(breakdown)
        denominator = sum(weight for _name, _value, weight in values)
        if denominator <= 0:
            return 0.0
        score = sum(value * weight for _name, value, weight in values) / denominator
        return max(0.0, min(1.0, score))

    def weights_for(self, breakdown: ScoreBreakdown) -> tuple[tuple[str, float], ...]:
        """返回本候选实际采用的配置权重（缺失分项不列入）。"""
        return tuple(
            (name, weight) for name, _value, weight in self._available_components(breakdown)
        )

    def _available_components(
        self,
        breakdown: ScoreBreakdown,
    ) -> list[tuple[str, float, float]]:
        candidates = (
            (
                "learned_fusion_score"
                if breakdown.learned_fusion_score is not None
                else "normalized_similarity",
                breakdown.learned_fusion_score
                if breakdown.learned_fusion_score is not None
                else breakdown.normalized_similarity,
                self._weights.image_similarity,
            ),
            ("category_score", breakdown.category_score, self._weights.category),
            ("time_score", breakdown.time_score, self._weights.time),
            ("location_score", breakdown.location_score, self._weights.location),
        )
        available = [
            (name, float(value), float(weight))
            for name, value, weight in candidates
            if value is not None and weight > 0
        ]
        return available

    def rank(
        self,
        candidates: Sequence[MatchCandidate],
        *,
        limit: int,
    ) -> list[MatchCandidate]:
        """把最终分数写回 breakdown 后降序排列，平分时按记录 ID 稳定排序。"""
        if limit < 0:
            raise ValueError("limit 不能为负数")
        scored: list[MatchCandidate] = []
        for candidate in candidates:
            breakdown = candidate.breakdown
            if self._modality_fusion_model is not None and breakdown.modality_scores:
                modality_scores = dict(breakdown.modality_scores)
                breakdown = replace(
                    breakdown,
                    learned_fusion_score=self._modality_fusion_model.score(modality_scores),
                    fusion_contributions=self._modality_fusion_model.contributions(modality_scores),
                )
            final_score = self.final_score(breakdown)
            scored.append(
                replace(
                    candidate,
                    final_score=final_score,
                    breakdown=replace(
                        breakdown,
                        final_score=final_score,
                        weights=self.weights_for(breakdown),
                    ),
                )
            )
        scored.sort(key=lambda candidate: (-candidate.final_score, candidate.found_item_id))
        return scored[:limit]


__all__ = ["CandidateRanker"]
