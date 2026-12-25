"""图文匹配业务服务。

本服务负责编排：
1. 权限校验；
2. 读取寻物/招领记录（通过仓储）；
3. 调用 AI 层完成特征提取、候选筛选与排序；
4. 保存可解释的匹配结果。

AI 层不直接访问数据库，数据库写入只发生在本服务调用的仓储中。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from statistics import mean
from typing import TYPE_CHECKING

from app.ai.similarity import SimilarityCalculator
from app.core.exceptions import ModelNotAvailableError, NotFoundError, ValidationError
from app.models.found_item import FoundItem
from app.models.matching import MatchCandidate, MatchQuery, MatchResult, ScoreBreakdown
from app.models.user import User
from app.services.permission_service import Action

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.ai.candidate_filter import CandidateFilter
    from app.ai.feature_extractor import ImageFeatureExtractor, TextFeatureExtractor
    from app.ai.matching_explainer import MatchingExplainer
    from app.ai.ranking import CandidateRanker
    from app.core.config import MatchingConfig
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
        matching_config: MatchingConfig | None = None,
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
        self._matching_config = matching_config
        self._similarity = SimilarityCalculator()

    def find_candidates(
        self,
        actor: User,
        query: MatchQuery,
        *,
        include_explanation: bool = True,
    ) -> MatchResult:
        """从开放招领记录中检索候选并按可用模态与结构化信息排序。"""
        self._permissions.require(actor, Action.TRIGGER_MATCHING)
        if query.lost_item_id is not None:
            lost_item = self._lost_items.get_by_id(query.lost_item_id)
            if lost_item is None:
                raise NotFoundError(f"寻物记录不存在：{query.lost_item_id}")
            self._permissions.require_owner_or_admin(
                actor,
                lost_item.owner_id,
                action=Action.TRIGGER_MATCHING,
            )

        time_window = self._candidate_filter.time_window_hours
        since = (
            query.lost_at - timedelta(hours=time_window)
            if query.lost_at is not None
            else None
        )
        # 先按时间下限多取一些记录，再检查双向时间窗。类别只影响优先级，避免漏掉分类不同的同一件物品。
        retrieval_limit = max(query.limit, self._candidate_filter.candidate_limit)
        candidates = self._found_items.list_open_candidates(
            category=None,
            since=since,
            limit=retrieval_limit,
        )
        filtered = self._candidate_filter.filter(
            category=query.category,
            location=query.location,
            lost_at=query.lost_at,
            candidates=candidates,
            limit=min(query.limit, self._candidate_filter.candidate_limit),
        )
        return self._rank_records(query, filtered, include_explanation=include_explanation)

    def run_for_lost_item(self, actor: User, lost_item_id: int) -> MatchResult:
        """针对某条寻物记录执行一次完整匹配并保存结果。"""
        self._permissions.require(actor, Action.TRIGGER_MATCHING)
        lost_item = self._lost_items.get_by_id(lost_item_id)
        if lost_item is None:
            raise NotFoundError(f"寻物记录不存在：{lost_item_id}")
        self._permissions.require_owner_or_admin(
            actor,
            lost_item.owner_id,
            action=Action.TRIGGER_MATCHING,
        )
        query = MatchQuery(
            lost_item_id=lost_item_id,
            raw_text=lost_item.description,
            image_paths=lost_item.image_paths,
            category=lost_item.category,
            location=lost_item.location,
            lost_at=lost_item.lost_at,
            limit=self._candidate_filter.candidate_limit,
        )
        result = self.find_candidates(actor, query)
        run_id = self.save_result(actor, result)
        return replace(result, run_id=run_id)

    def save_result(self, actor: User, result: MatchResult) -> int:
        """持久化匹配结果并返回运行 ID。"""
        self._permissions.require(actor, Action.TRIGGER_MATCHING)
        lost_item_id = result.query.lost_item_id
        if lost_item_id is None:
            raise ValidationError("只有关联已保存寻物记录的结果可以持久化")
        lost_item = self._lost_items.get_by_id(lost_item_id)
        if lost_item is None:
            raise NotFoundError(f"寻物记录不存在：{lost_item_id}")
        self._permissions.require_owner_or_admin(
            actor,
            lost_item.owner_id,
            action=Action.TRIGGER_MATCHING,
        )
        return self._results.save_result(result)

    def _rank_records(
        self,
        query: MatchQuery,
        records: list[FoundItem],
        *,
        include_explanation: bool,
    ) -> MatchResult:
        if not records:
            return MatchResult(query=query, candidates=())

        image_paths = list(query.image_paths)
        for record in records:
            image_paths.extend(record.image_paths)
        # 查询和候选可能引用同一张图。按首次出现的顺序去重，便于将批量编码结果映射回路径。
        unique_image_paths = list(dict.fromkeys(image_paths))
        image_vectors: dict[str, tuple[float, ...]] = {}
        text_vectors: dict[str, tuple[float, ...]] = {}
        model_available = True
        warnings: list[str] = []

        try:
            if unique_image_paths:
                vectors = self._image_extractor.extract_images(unique_image_paths)
                image_vectors = dict(zip(unique_image_paths, vectors, strict=True))
            texts: list[str] = []
            if query.raw_text.strip():
                texts.append(query.raw_text)
            texts.extend(record.description for record in records)
            if texts:
                encoded_texts = self._text_extractor.extract_texts(texts)
                text_vectors = dict(zip(texts, encoded_texts, strict=True))
        except ModelNotAvailableError as exc:
            # 丢弃已算出的部分向量，让所有候选统一按可用的类别、时间和地点信息评分。
            model_available = False
            image_vectors.clear()
            text_vectors.clear()
            warnings.append(f"本地模型不可用：{exc.message}")

        query_images = [image_vectors[path] for path in query.image_paths if path in image_vectors]
        query_text = text_vectors.get(query.raw_text) if query.raw_text.strip() else None
        config = self._matching_config
        window_hours = (
            config.time_window_hours
            if config is not None
            else self._candidate_filter.time_window_hours
        )
        radius_km = config.location_radius_km if config is not None else 0.0

        provisional: list[MatchCandidate] = []
        records_by_id: dict[int, FoundItem] = {}
        for record in records:
            if record.id is None or record.id <= 0:
                warnings.append("跳过没有有效数据库 ID 的招领候选。")
                continue
            candidate_images = [
                image_vectors[path] for path in record.image_paths if path in image_vectors
            ]
            candidate_text = text_vectors.get(record.description)
            modality_scores: dict[str, float] = {}
            if query_images and candidate_images:
                modality_scores["image_to_image"] = mean(
                    self._similarity.cosine_similarity(query_image, candidate_image)
                    for query_image in query_images
                    for candidate_image in candidate_images
                )
            if query_images and candidate_text is not None:
                modality_scores["image_to_text"] = mean(
                    self._similarity.cosine_similarity(query_image, candidate_text)
                    for query_image in query_images
                )
            if query_text is not None and candidate_images:
                modality_scores["text_to_image"] = mean(
                    self._similarity.cosine_similarity(query_text, candidate_image)
                    for candidate_image in candidate_images
                )
            if query_text is not None and candidate_text is not None:
                modality_scores["text_to_text"] = self._similarity.cosine_similarity(
                    query_text,
                    candidate_text,
                )

            # 每个可用的图文组合占一份权重，避免图片多的记录在求均值时占优。
            model_similarity = mean(modality_scores.values()) if modality_scores else None
            normalized_similarity = (
                self._similarity.normalize_similarity(model_similarity)
                if model_similarity is not None
                else None
            )
            breakdown = ScoreBreakdown(
                model_similarity=model_similarity,
                normalized_similarity=normalized_similarity,
                category_score=self._similarity.category_score(query.category, record.category),
                time_score=self._similarity.time_proximity_score(
                    query.lost_at,
                    record.found_at,
                    window_hours=window_hours,
                ),
                location_score=self._similarity.location_proximity_score(
                    query.location,
                    record.location,
                    radius_km=radius_km,
                ),
                modality_scores=tuple(modality_scores.items()),
            )
            provisional.append(
                MatchCandidate(
                    found_item_id=record.id,
                    final_score=0.0,
                    breakdown=breakdown,
                )
            )
            records_by_id[record.id] = record

        ranked = self._ranker.rank(provisional, limit=len(provisional))
        if include_explanation:
            ranked = [
                replace(
                    candidate,
                    explanation=self._explainer.explain(
                        candidate=candidate,
                        found_item=records_by_id[candidate.found_item_id],
                        query=query,
                    ),
                )
                for candidate in ranked
            ]
        return MatchResult(
            query=query,
            candidates=tuple(ranked),
            model_available=model_available,
            warnings=tuple(warnings),
        )


__all__ = ["MatchingService"]
