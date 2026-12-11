"""Tests for the trainable Chinese-CLIP modality fusion scorer."""

from __future__ import annotations

import pytest
from app.ai.modality_fusion import FEATURE_NAMES, MODALITY_NAMES, ModalityFusionModel
from app.ai.ranking import CandidateRanker
from app.core.config import load_config
from app.models.matching import MatchCandidate, ScoreBreakdown


def _model(coefficients: tuple[float, ...] | None = None) -> ModalityFusionModel:
    return ModalityFusionModel(
        means=tuple(0.0 for _ in FEATURE_NAMES),
        scales=tuple(1.0 for _ in FEATURE_NAMES),
        coefficients=coefficients or tuple(0.0 for _ in FEATURE_NAMES),
        intercept=0.0,
    )


def test_missing_modalities_are_zero_filled_and_marked_unavailable() -> None:
    model = _model()

    features = model.to_features({"text_to_text": 0.25})

    assert len(features) == 8
    assert features[:4] == (0.0, 0.0, 0.0, 0.625)
    assert features[4:] == (0.0, 0.0, 0.0, 1.0)


def test_modal_fusion_rejects_invalid_cosine_scores() -> None:
    with pytest.raises(ValueError, match="范围内的有限余弦分数"):
        _model().to_features({"text_to_text": 1.1})


def test_ranker_combines_learned_modal_score_with_context_weights() -> None:
    coefficients = [0.0] * len(FEATURE_NAMES)
    coefficients[MODALITY_NAMES.index("text_to_text")] = 1.0
    ranker = CandidateRanker(
        load_config(env={}).matching.weights,
        low_confidence_threshold=0.35,
        modality_fusion_model=_model(tuple(coefficients)),
    )
    weaker_context = MatchCandidate(
        found_item_id=1,
        final_score=0.0,
        breakdown=ScoreBreakdown(
            modality_scores=(("text_to_text", 0.8),),
            time_score=0.1,
            location_score=0.1,
        ),
    )
    stronger_context = MatchCandidate(
        found_item_id=2,
        final_score=0.0,
        breakdown=ScoreBreakdown(
            modality_scores=(("text_to_text", 0.6),),
            time_score=0.9,
            location_score=0.9,
        ),
    )

    ranked = ranker.rank([weaker_context, stronger_context], limit=2)

    assert [candidate.found_item_id for candidate in ranked] == [2, 1]
    assert ranked[0].breakdown.weights == (
        ("learned_fusion_score", 0.55),
        ("time_score", 0.15),
        ("location_score", 0.15),
    )
