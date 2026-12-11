"""Supervised fusion of Chinese-CLIP modality similarities for ranking."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

MODALITY_NAMES: tuple[str, ...] = (
    "image_to_image",
    "image_to_text",
    "text_to_image",
    "text_to_text",
)
FEATURE_NAMES: tuple[str, ...] = MODALITY_NAMES + tuple(
    f"available_{name}" for name in MODALITY_NAMES
)


@dataclass(frozen=True, slots=True)
class ModalityFusionModel:
    """Standardized logistic-regression coefficients saved as portable JSON."""

    means: tuple[float, ...]
    scales: tuple[float, ...]
    coefficients: tuple[float, ...]
    intercept: float
    feature_names: tuple[str, ...] = FEATURE_NAMES
    model_version: str = "standardized-logistic-modality-fusion-v2"

    def __post_init__(self) -> None:
        expected = len(FEATURE_NAMES)
        if not all(
            len(values) == expected
            for values in (self.means, self.scales, self.coefficients, self.feature_names)
        ):
            raise ValueError(f"模态融合模型必须包含 {expected} 个特征")
        if self.feature_names != FEATURE_NAMES:
            raise ValueError("模态融合模型特征顺序与当前程序不兼容")
        if any(
            not math.isfinite(value) for value in (*self.means, *self.scales, *self.coefficients)
        ):
            raise ValueError("模态融合参数必须为有限数值")
        if any(scale <= 0 for scale in self.scales):
            raise ValueError("模态融合标准差必须大于 0")
        if not math.isfinite(self.intercept):
            raise ValueError("模态融合截距必须为有限数值")

    @classmethod
    def from_json(cls, path: Path) -> ModalityFusionModel:
        """Load a model produced by ``scripts/train_modality_ranker.py``."""
        payload = json.loads(path.read_text(encoding="utf-8"))
        scaler = payload["scaler"]
        linear = payload["linear_model"]
        return cls(
            means=tuple(float(value) for value in scaler["mean"]),
            scales=tuple(float(value) for value in scaler["scale"]),
            coefficients=tuple(float(value) for value in linear["coefficients"]),
            intercept=float(linear["intercept"]),
            feature_names=tuple(payload["feature_names"]),
            model_version=str(payload["model_version"]),
        )

    def to_features(
        self,
        modality_scores: Mapping[str, float],
    ) -> tuple[float, ...]:
        """Normalize CLIP scores and retain availability flags.

        Time and location are intentionally excluded: the current event metadata is
        synthetic, so it must not teach the learned model a false context weight.
        """
        normalized: list[float] = []
        available: list[float] = []
        for name in MODALITY_NAMES:
            score = modality_scores.get(name)
            if score is None:
                normalized.append(0.0)
                available.append(0.0)
                continue
            score = float(score)
            if not math.isfinite(score) or not -1.0 <= score <= 1.0:
                raise ValueError(f"{name} 必须是 [-1, 1] 范围内的有限余弦分数")
            normalized.append((score + 1.0) / 2.0)
            available.append(1.0)
        return tuple(normalized + available)

    def _standardized(
        self,
        modality_scores: Mapping[str, float],
    ) -> tuple[float, ...]:
        features = self.to_features(modality_scores)
        return tuple(
            (value - mean) / scale
            for value, mean, scale in zip(features, self.means, self.scales, strict=True)
        )

    def decision_value(
        self,
        modality_scores: Mapping[str, float],
    ) -> float:
        """Return the learned linear score before logistic squashing."""
        return self.intercept + sum(
            value * coefficient
            for value, coefficient in zip(
                self._standardized(modality_scores),
                self.coefficients,
                strict=True,
            )
        )

    def score(
        self,
        modality_scores: Mapping[str, float],
    ) -> float:
        """Map the ranking score to [0, 1]; this is not a match probability."""
        decision = max(-30.0, min(30.0, self.decision_value(modality_scores)))
        return 1.0 / (1.0 + math.exp(-decision))

    def contributions(
        self,
        modality_scores: Mapping[str, float],
    ) -> tuple[tuple[str, float], ...]:
        """Return per-modality contributions to the learned AI score."""
        standardized = self._standardized(modality_scores)
        contributions = []
        for index, name in enumerate(MODALITY_NAMES):
            availability_index = index + len(MODALITY_NAMES)
            score_term = standardized[index] * self.coefficients[index]
            availability_term = (
                standardized[availability_index] * self.coefficients[availability_index]
            )
            contributions.append((name, score_term + availability_term))
        return tuple(contributions)


__all__ = ["FEATURE_NAMES", "MODALITY_NAMES", "ModalityFusionModel"]
