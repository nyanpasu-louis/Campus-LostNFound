"""评估流程编排。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class EvaluationReport:
    """一次离线评估的汇总结果。"""

    sample_count: int
    precision: dict[int, float] = field(default_factory=dict)
    recall: dict[int, float] = field(default_factory=dict)
    mrr: float = 0.0
    notes: tuple[str, ...] = ()


class Evaluator:
    """离线评估器骨架。"""

    def __init__(self, *, ks: Sequence[int] = (1, 3, 5, 10)) -> None:
        self._ks = tuple(sorted({k for k in ks if k > 0}))

    def evaluate(
        self,
        *,
        ranked_matches: Sequence[Sequence[int]],
        ground_truth: Sequence[set[int]],
    ) -> EvaluationReport:
        """根据排序结果与标注真值计算指标。

        TODO(成员2)：校验输入长度一致、真值非空，并输出可复现的报告。
        """
        raise NotImplementedError("TODO(成员2)：实现离线评估")


__all__ = ["EvaluationReport", "Evaluator"]
