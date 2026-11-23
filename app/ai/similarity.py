"""相似度与接近程度计算。

取值范围约定：
- ``cosine_similarity``：[-1, 1]；
- ``normalize_similarity``：输出 [0, 1]；
- ``category_score``：完全相同为 1，否则为 0（后续可扩展为类别层级相似度）；
- ``time_proximity_score`` / ``location_proximity_score``：输出 [0, 1]。
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime


class SimilarityCalculator:
    """图文相似度与辅助评分接口骨架。"""

    def cosine_similarity(
        self,
        left: Sequence[float],
        right: Sequence[float],
    ) -> float:
        """计算两个向量的余弦相似度。

        TODO(成员2)：校验维度一致与零向量，避免除零错误。
        """
        raise NotImplementedError("TODO(成员2)：实现余弦相似度")

    def normalize_similarity(self, raw_similarity: float) -> float:
        """把 [-1, 1] 的余弦相似度映射到 [0, 1]。

        TODO(成员2)：明确映射公式并在文档与测试中固定，禁止直接当作概率。
        """
        raise NotImplementedError("TODO(成员2)：实现相似度归一化")

    def category_score(
        self,
        query_category: str | None,
        candidate_category: str | None,
    ) -> float:
        """计算类别匹配分。TODO(成员2)。"""
        raise NotImplementedError("TODO(成员2)：实现类别匹配分")

    def time_proximity_score(
        self,
        query_time: datetime | None,
        candidate_time: datetime | None,
        *,
        window_hours: float,
    ) -> float:
        """计算时间接近程度。TODO(成员2)：时间缺失时给出明确的默认分。"""
        raise NotImplementedError("TODO(成员2)：实现时间接近程度")

    def location_proximity_score(
        self,
        query_location: str | None,
        candidate_location: str | None,
        *,
        radius_km: float,
    ) -> float:
        """计算地点接近程度。

        TODO(成员2)：校园场景可先采用文本/楼宇别名匹配，后续再考虑坐标距离。
        """
        raise NotImplementedError("TODO(成员2)：实现地点接近程度")


__all__ = ["SimilarityCalculator"]
