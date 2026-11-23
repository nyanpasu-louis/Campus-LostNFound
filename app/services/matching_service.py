"""图文匹配业务服务骨架。

本服务负责编排：
1. 权限校验；
2. 读取寻物/招领记录（通过仓储）；
3. 调用 AI 层完成特征提取、候选筛选与排序；
4. 保存可解释的匹配结果。

AI 层不直接访问数据库，数据库写入只发生在本服务调用的仓储中。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.models.matching import MatchQuery, MatchResult
from app.models.user import User

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.ai.candidate_filter import CandidateFilter
    from app.ai.feature_extractor import ImageFeatureExtractor, TextFeatureExtractor
    from app.ai.matching_explainer import MatchingExplainer
    from app.ai.ranking import CandidateRanker
    from app.services.permission_service import PermissionService
    from app.storage.repositories.found_repository import FoundItemRepository
    from app.storage.repositories.lost_repository import LostItemRepository
    from app.storage.repositories.matching_repository import MatchingResultRepository


class MatchingService:
    """图文匹配业务服务。"""

    def __init__(
        self,
        *,
        permissions: PermissionService,
        lost_items: LostItemRepository,
        found_items: FoundItemRepository,
        results: MatchingResultRepository,
        candidate_filter: CandidateFilter,
        image_extractor: ImageFeatureExtractor,
        text_extractor: TextFeatureExtractor,
        ranker: CandidateRanker,
        explainer: MatchingExplainer,
    ) -> None:
        self._permissions = permissions
        self._lost_items = lost_items
        self._found_items = found_items
        self._results = results
        self._candidate_filter = candidate_filter
        self._image_extractor = image_extractor
        self._text_extractor = text_extractor
        self._ranker = ranker
        self._explainer = explainer

    def find_candidates(
        self,
        actor: User,
        query: MatchQuery,
        *,
        include_explanation: bool = True,
    ) -> MatchResult:
        """根据寻物信息检索可能匹配的招领记录。

        TODO(成员2)：
        1. 校验权限与查询参数；
        2. 通过仓储读取可参与匹配的招领记录；
        3. 候选筛选 → 特征提取 → 相似度计算 → 综合排序；
        4. 模型不可用时返回已标记 ``degraded`` 的结果，而不是抛异常；
        5. 生成可解释的匹配依据，禁止输出“相同概率”。
        """
        raise NotImplementedError("TODO(成员2)：实现候选检索与排序")

    def run_for_lost_item(self, actor: User, lost_item_id: int) -> MatchResult:
        """针对某条寻物记录执行一次完整匹配并保存结果。"""
        raise NotImplementedError("TODO(成员2)：实现寻物记录匹配任务")

    def save_result(self, actor: User, result: MatchResult) -> int:
        """持久化匹配结果并返回运行 ID。"""
        raise NotImplementedError("TODO(成员2/成员4)：实现匹配结果保存")


__all__ = ["MatchingService"]
