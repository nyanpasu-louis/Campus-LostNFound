"""匹配查询与匹配结果模型。

评分术语约定（不得混用）：

- ``model_similarity``：Chinese-CLIP 原始余弦相似度，取值范围 [-1, 1]；
- ``normalized_similarity``：归一化到 [0, 1] 的模型相似度；
- ``final_score``：融合类别、时间、地点后的业务排序分数，只用于排序，
  **不得**解释为“物品相同的概率”。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core.exceptions import ValidationError
from app.utils.time_utils import ensure_utc, utc_now

_OPTIONAL_UNIT_SCORE_FIELDS = (
    "normalized_similarity",
    "learned_fusion_score",
    "category_score",
    "time_score",
    "location_score",
)


@dataclass(frozen=True, slots=True)
class MatchQuery:
    """一次图文匹配查询。"""

    lost_item_id: int | None = None
    raw_text: str = ""
    image_paths: tuple[str, ...] = ()
    category: str | None = None
    location: str | None = None
    lost_at: datetime | None = None
    limit: int = 20

    def __post_init__(self) -> None:
        if not self.raw_text.strip() and not self.image_paths:
            raise ValidationError("匹配查询至少需要文字描述或图片之一")
        if self.limit < 1:
            raise ValidationError("候选数量必须大于 0")
        if self.lost_item_id is not None and self.lost_item_id <= 0:
            raise ValidationError("lost_item_id 必须为正整数")
        if self.lost_at is not None:
            object.__setattr__(self, "lost_at", ensure_utc(self.lost_at))


@dataclass(frozen=True, slots=True)
class ScoreBreakdown:
    """单个候选的评分明细。

    ``None`` 表示该分项因输入缺失而未参与本次排序；模态分保留原始余弦值。
    """

    model_similarity: float | None = None
    normalized_similarity: float | None = None
    learned_fusion_score: float | None = None
    category_score: float | None = None
    time_score: float | None = None
    location_score: float | None = None
    final_score: float = 0.0
    weights: tuple[tuple[str, float], ...] = ()
    modality_scores: tuple[tuple[str, float], ...] = ()
    fusion_contributions: tuple[tuple[str, float], ...] = ()

    def __post_init__(self) -> None:
        for name in _OPTIONAL_UNIT_SCORE_FIELDS:
            value = getattr(self, name)
            if value is None:
                continue
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValidationError(f"{name} 必须是数字")
            if not math.isfinite(float(value)) or not 0.0 <= float(value) <= 1.0:
                raise ValidationError(f"{name} 必须位于 [0, 1] 区间")
        if not isinstance(self.final_score, (int, float)) or isinstance(self.final_score, bool):
            raise ValidationError("final_score 必须是数字")
        if not math.isfinite(float(self.final_score)) or not 0.0 <= float(self.final_score) <= 1.0:
            raise ValidationError("final_score 必须位于 [0, 1] 区间")
        if self.model_similarity is not None and (
            not math.isfinite(float(self.model_similarity))
            or not -1.0 <= float(self.model_similarity) <= 1.0
        ):
            raise ValidationError("model_similarity 必须位于 [-1, 1] 区间")
        if not isinstance(self.modality_scores, tuple):
            raise ValidationError("modality_scores 必须是元组")
        names: set[str] = set()
        for name, score in self.modality_scores:
            if name not in {
                "image_to_image",
                "image_to_text",
                "text_to_image",
                "text_to_text",
                "time_score",
                "location_score",
            }:
                raise ValidationError(f"未知的图文模态名称：{name}")
            if name in names:
                raise ValidationError(f"图文模态重复：{name}")
            names.add(name)
            if not math.isfinite(float(score)) or not -1.0 <= float(score) <= 1.0:
                raise ValidationError(f"{name} 必须位于 [-1, 1] 区间")
        contribution_names: set[str] = set()
        for name, contribution in self.fusion_contributions:
            if name not in {
                "image_to_image",
                "image_to_text",
                "text_to_image",
                "text_to_text",
                "time_score",
                "location_score",
            }:
                raise ValidationError(f"未知的模态融合贡献：{name}")
            if name in contribution_names:
                raise ValidationError(f"模态融合贡献重复：{name}")
            contribution_names.add(name)
            if not math.isfinite(float(contribution)):
                raise ValidationError(f"{name} 融合贡献必须为有限数值")
        weight_names: set[str] = set()
        for name, weight in self.weights:
            if name in weight_names:
                raise ValidationError(f"评分权重重复：{name}")
            weight_names.add(name)
            if not math.isfinite(float(weight)) or weight < 0:
                raise ValidationError(f"{name} 权重必须是非负有限数")

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_similarity": self.model_similarity,
            "normalized_similarity": self.normalized_similarity,
            "learned_fusion_score": self.learned_fusion_score,
            "category_score": self.category_score,
            "time_score": self.time_score,
            "location_score": self.location_score,
            "final_score": self.final_score,
            "weights": dict(self.weights),
            "modality_scores": dict(self.modality_scores),
            "fusion_contributions": dict(self.fusion_contributions),
        }


@dataclass(frozen=True, slots=True)
class MatchCandidate:
    """一条候选招领记录及其匹配依据。"""

    found_item_id: int
    final_score: float
    breakdown: ScoreBreakdown
    explanation: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.found_item_id <= 0:
            raise ValidationError("found_item_id 必须为正整数")
        if not 0.0 <= self.final_score <= 1.0:
            raise ValidationError("final_score 必须位于 [0, 1] 区间")
        if not isinstance(self.explanation, tuple):
            raise ValidationError("explanation 必须是字符串元组")

    def is_low_confidence(self, threshold: float) -> bool:
        """分数低于阈值时视为低可信候选，UI 应明确提示。"""
        return self.final_score < threshold


@dataclass(frozen=True, slots=True)
class MatchResult:
    """一次匹配任务的完整结果。"""

    query: MatchQuery
    candidates: tuple[MatchCandidate, ...] = ()
    model_available: bool = True
    generated_at: datetime = field(default_factory=utc_now)
    warnings: tuple[str, ...] = ()
    run_id: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "generated_at", ensure_utc(self.generated_at))
        if not isinstance(self.candidates, tuple):
            raise ValidationError("candidates 必须是元组")
        if not isinstance(self.warnings, tuple):
            raise ValidationError("warnings 必须是字符串元组")
        if self.run_id is not None and self.run_id <= 0:
            raise ValidationError("run_id 必须是正整数")

    @property
    def degraded(self) -> bool:
        """是否在缺少本地模型的情况下运行（降级模式）。"""
        return not self.model_available

    def top(self, limit: int) -> tuple[MatchCandidate, ...]:
        """按当前顺序截取前 ``limit`` 条候选。"""
        if limit < 0:
            raise ValidationError("limit 不能为负数")
        return self.candidates[:limit]


__all__ = ["MatchCandidate", "MatchQuery", "MatchResult", "ScoreBreakdown"]
