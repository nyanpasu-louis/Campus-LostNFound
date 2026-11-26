"""相似度与接近程度计算。

取值范围约定：
- ``cosine_similarity``：[-1, 1]；
- ``normalize_similarity``：输出 [0, 1]；
- ``category_score``：完全相同为 1，否则为 0（后续可扩展为类别层级相似度）；
- ``time_proximity_score`` / ``location_proximity_score``：输出 [0, 1]。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime

from app.ai.location_matching import score_location


class SimilarityCalculator:
    """图文相似度与结构化辅助评分。"""

    def cosine_similarity(
        self,
        left: Sequence[float],
        right: Sequence[float],
    ) -> float:
        """计算两个向量的余弦相似度；特征提取器通常已做 L2 归一化。"""
        if not left or not right:
            raise ValueError("余弦相似度需要非空向量")
        if len(left) != len(right):
            raise ValueError(f"向量维度不一致：{len(left)} 与 {len(right)}")
        if any(not math.isfinite(float(value)) for value in (*left, *right)):
            raise ValueError("向量必须只包含有限数值")
        left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
        right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
        if left_norm == 0 or right_norm == 0:
            raise ValueError("余弦相似度不接受零向量")
        score = sum(float(a) * float(b) for a, b in zip(left, right, strict=True))
        return max(-1.0, min(1.0, score / (left_norm * right_norm)))

    def normalize_similarity(self, raw_similarity: float) -> float:
        """把原始余弦线性映射到 [0, 1]；结果不是概率。"""
        if not math.isfinite(float(raw_similarity)) or not -1.0 <= raw_similarity <= 1.0:
            raise ValueError("原始余弦相似度必须位于 [-1, 1]")
        return (float(raw_similarity) + 1.0) / 2.0

    def category_score(
        self,
        query_category: str | None,
        candidate_category: str | None,
    ) -> float | None:
        """类别大小写不敏感精确匹配；任何一方缺失时跳过该项。"""
        if not query_category or not candidate_category:
            return None
        return float(query_category.strip().casefold() == candidate_category.strip().casefold())

    def time_proximity_score(
        self,
        query_time: datetime | None,
        candidate_time: datetime | None,
        *,
        window_hours: float,
    ) -> float | None:
        """在配置时间窗内线性衰减；缺少一侧时间时跳过该项。"""
        if query_time is None or candidate_time is None:
            return None
        if window_hours < 0:
            raise ValueError("window_hours 不能为负数")
        delta_hours = abs((query_time - candidate_time).total_seconds()) / 3600.0
        if window_hours == 0:
            return float(delta_hours == 0)
        return max(0.0, 1.0 - delta_hours / window_hours)

    def location_proximity_score(
        self,
        query_location: str | None,
        candidate_location: str | None,
        *,
        radius_km: float,
    ) -> float | None:
        """按校区/楼宇/楼层/房间共同粒度计分，不调用外部 API。

        ``radius_km`` 保留在公共接口中供后续坐标匹配扩展；当前校园目录使用
        确定性的层级名称与别名规则。
        """
        if not query_location or not candidate_location:
            return None
        if radius_km < 0:
            raise ValueError("radius_km 不能为负数")
        return score_location(query_location, candidate_location).score


__all__ = ["SimilarityCalculator"]
