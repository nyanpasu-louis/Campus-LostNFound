"""匹配依据解释。

UI 必须展示“为什么推荐这条记录”的可读说明，并明确 AI 只提供线索。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.models.matching import MatchCandidate

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import MatchingConfig
    from app.models.found_item import FoundItem


class MatchingExplainer:
    """生成可解释的匹配依据。"""

    def __init__(self, config: MatchingConfig | None = None) -> None:
        self._config = config

    def explain(
        self,
        *,
        candidate: MatchCandidate,
        found_item: FoundItem,
    ) -> tuple[str, ...]:
        """生成逐条匹配依据。

        TODO(成员2)：输出示例
        - “图片相似度较高（归一化后 0.82）”
        - “类别一致：雨伞”
        - “拾得时间与丢失时间相差约 3 小时”
        - “地点都在图书馆附近”
        低可信候选必须附带“仅供参考”的提示。
        """
        raise NotImplementedError("TODO(成员2)：实现匹配依据解释")

    def disclaimer(self) -> str:
        """统一的免责说明，UI 在结果页必须展示。"""
        return "AI 匹配仅提供线索，不代表物品归属判定；认领需由拾得者人工核验。"


__all__ = ["MatchingExplainer"]
