"""评估结果可视化。

可选依赖（如 matplotlib）只在函数内部延迟导入，避免影响基础运行环境。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


def plot_score_distribution(
    scores: Sequence[float],
    *,
    destination: Path,
    title: str = "候选分数分布",
) -> Path:
    """绘制分数分布图并保存。

    TODO(成员2)：如确定引入 matplotlib，需在 requirements 中单独说明。
    """
    raise NotImplementedError("TODO(成员2)：实现分数分布图")


def plot_metrics(
    metrics: Mapping[str, float],
    *,
    destination: Path,
    title: str = "评估指标",
) -> Path:
    """绘制指标对比图。"""
    raise NotImplementedError("TODO(成员2)：实现指标对比图")


def as_table(report: Any) -> list[dict[str, Any]]:
    """把评估报告转换为表格行（供 UI 展示）。"""
    raise NotImplementedError("TODO(成员2)：实现报告表格转换")


__all__ = ["as_table", "plot_metrics", "plot_score_distribution"]
