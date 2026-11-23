"""匹配评估指标定义。

评估数据必须来自人工标注或可追溯的真实样本，禁止使用伪造数据得出结论。
"""

from __future__ import annotations


def precision_at_k(relevance: list[bool], k: int) -> float:
    """计算 P@K。

    TODO(成员2)：校验 ``k > 0`` 与 ``len(relevance) >= k``。
    """
    raise NotImplementedError("TODO(成员2)：实现 P@K")


def recall_at_k(relevance: list[bool], total_relevant: int, k: int) -> float:
    """计算 R@K。

    TODO(成员2)：``total_relevant`` 为 0 时的返回值需明确。
    """
    raise NotImplementedError("TODO(成员2)：实现 R@K")


def mean_reciprocal_rank(rankings: list[list[bool]]) -> float:
    """计算 MRR（首个相关结果排名的倒数均值）。"""
    raise NotImplementedError("TODO(成员2)：实现 MRR")


__all__ = ["mean_reciprocal_rank", "precision_at_k", "recall_at_k"]
