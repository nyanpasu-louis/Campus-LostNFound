"""匹配依据解释。

UI 必须展示“为什么推荐这条记录”的可读说明，并明确 AI 只提供线索。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.ai.location_matching import score_location
from app.models.matching import MatchCandidate, MatchQuery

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
        query: MatchQuery | None = None,
    ) -> tuple[str, ...]:
        """说明可用模态、结构化分项、实际权重和低可信提示。"""
        breakdown = candidate.breakdown
        modality_labels = {
            "image_to_image": "图→图",
            "image_to_text": "图→文",
            "text_to_image": "文→图",
            "text_to_text": "文→文",
        }
        reasons: list[str] = []
        if breakdown.modality_scores:
            modalities = "，".join(
                f"{modality_labels[name]}余弦 {score:.3f}"
                for name, score in breakdown.modality_scores
            )
            reasons.append(f"Chinese-CLIP 可用模态：{modalities}。")
            if (
                breakdown.model_similarity is not None
                and breakdown.normalized_similarity is not None
            ):
                reasons.append(
                    f"模态原始余弦均值 {breakdown.model_similarity:.3f}，"
                    f"映射分 {breakdown.normalized_similarity:.3f}（不是概率）。"
                )
            if breakdown.learned_fusion_score is not None:
                reasons.append(
                    f"训练得到的图文融合分 {breakdown.learned_fusion_score:.3f}"
                    "（0–1 展示分，不是匹配概率）。"
                )
                effects = "，".join(
                    f"{modality_labels.get(name, name)} {value:+.3f}"
                    for name, value in breakdown.fusion_contributions
                )
                if effects:
                    reasons.append(
                        f"学习到的模态线性贡献（logit 刻度，含输入可用性项）：{effects}。"
                    )
        elif breakdown.normalized_similarity is None:
            reasons.append("本地模型不可用，本候选没有模型相似度分。")

        if breakdown.category_score is None:
            reasons.append("类别信息不完整，类别分未参与。")
        elif query is not None and query.category and found_item.category:
            if breakdown.category_score == 1.0:
                reasons.append(f"类别一致：{query.category}，类别分 1.00。")
            else:
                reasons.append(
                    f"类别不同：查询为“{query.category}”，候选为“{found_item.category}”，"
                    f"类别分 {breakdown.category_score:.2f}。"
                )
        else:
            reasons.append(f"类别分 {breakdown.category_score:.2f}。")

        if breakdown.time_score is None:
            reasons.append("丢失时间或拾得时间缺失，时间分未参与。")
        elif query is not None and query.lost_at and found_item.found_at:
            delta_hours = abs((query.lost_at - found_item.found_at).total_seconds()) / 3600.0
            reasons.append(
                f"丢失与拾得时间相差 {delta_hours:.1f} 小时，"
                f"时间接近分 {breakdown.time_score:.3f}。"
            )
        else:
            reasons.append(f"时间接近分 {breakdown.time_score:.3f}。")

        if breakdown.location_score is None:
            reasons.append("一方地点缺失，地点分未参与。")
        elif query is not None and query.location and found_item.location:
            location = score_location(query.location, found_item.location)
            reasons.append(
                f"地点：{location.shared_granularity}，{location.explanation}"
                f"地点分 {breakdown.location_score:.2f}。"
            )
        else:
            reasons.append(f"地点分 {breakdown.location_score:.2f}。")

        values = {
            "learned_fusion_score": breakdown.learned_fusion_score,
            "normalized_similarity": breakdown.normalized_similarity,
            "category_score": breakdown.category_score,
            "time_score": breakdown.time_score,
            "location_score": breakdown.location_score,
        }
        weight_terms = []
        for name, weight in breakdown.weights:
            value = values.get(name)
            if value is not None:
                weight_terms.append(f"{weight:.2f}×{value:.3f}")
        denominator = sum(weight for _name, weight in breakdown.weights)
        if weight_terms and denominator > 0:
            reasons.append(
                f"最终排序分 = ({' + '.join(weight_terms)}) / {denominator:.2f} "
                f"= {candidate.final_score:.3f}。"
            )
        else:
            reasons.append("没有可用评分项，最终排序分为 0.000。")

        if self._config is not None and candidate.is_low_confidence(
            self._config.low_confidence_threshold
        ):
            reasons.append("候选分数较低，仅供参考，请人工核验。")
        return tuple(reasons)

    def disclaimer(self) -> str:
        """统一的免责说明，UI 在结果页必须展示。"""
        return "AI 匹配仅提供线索，不代表物品归属判定；认领需由拾得者人工核验。"


__all__ = ["MatchingExplainer"]
