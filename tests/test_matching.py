"""匹配模型与评分约定测试。

具体的相似度计算与排序算法由成员2 后续实现；本文件先固定领域模型的
不变量，防止评分口径被随意改动。
"""

from __future__ import annotations

import pytest
from app.core.exceptions import ValidationError
from app.models.matching import MatchCandidate, MatchQuery, MatchResult, ScoreBreakdown
from app.utils.time_utils import utc_now


def test_score_breakdown_rejects_out_of_range_scores() -> None:
    with pytest.raises(ValidationError):
        ScoreBreakdown(normalized_similarity=1.2)


def test_model_similarity_range_is_cosine() -> None:
    with pytest.raises(ValidationError):
        ScoreBreakdown(model_similarity=-1.5)
    assert ScoreBreakdown(model_similarity=-1.0).model_similarity == -1.0


def test_match_query_requires_text_or_image() -> None:
    with pytest.raises(ValidationError):
        MatchQuery()


def test_match_result_marks_degraded_without_model() -> None:
    result = MatchResult(
        query=MatchQuery(raw_text="黑色雨伞"),
        candidates=(),
        model_available=False,
        generated_at=utc_now(),
    )
    assert result.degraded is True
    assert result.candidates == ()


def test_low_confidence_threshold() -> None:
    breakdown = ScoreBreakdown(final_score=0.2)
    candidate = MatchCandidate(found_item_id=3, final_score=0.2, breakdown=breakdown)
    assert candidate.is_low_confidence(0.35) is True
    assert candidate.is_low_confidence(0.1) is False


def test_explainer_disclaimer_states_no_ownership_decision() -> None:
    from app.ai.matching_explainer import MatchingExplainer

    text = MatchingExplainer().disclaimer()
    assert "不代表物品归属判定" in text
