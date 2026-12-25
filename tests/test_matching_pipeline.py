"""匹配服务的三种失主输入模态与动态评分测试。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.ai.candidate_filter import CandidateFilter
from app.ai.matching_explainer import MatchingExplainer
from app.ai.ranking import CandidateRanker
from app.ai.similarity import SimilarityCalculator
from app.core.config import load_config
from app.models.found_item import FoundItem, FoundItemStatus
from app.models.matching import MatchCandidate, MatchQuery, ScoreBreakdown
from app.models.user import User
from app.services.matching_service import MatchingService
from app.services.permission_service import PermissionService


class FakeImageExtractor:
    dimension = 2

    def __init__(self, vectors: dict[str, tuple[float, ...]]) -> None:
        self.vectors = vectors

    def extract_images(self, image_paths: Sequence[str]) -> list[tuple[float, ...]]:
        return [self.vectors[Path(path).name] for path in image_paths]


class FakeTextExtractor:
    dimension = 2

    def __init__(self, vectors: dict[str, tuple[float, ...]]) -> None:
        self.vectors = vectors

    def extract_texts(self, texts: Sequence[str]) -> list[tuple[float, ...]]:
        return [self.vectors[text] for text in texts]


class InMemoryFoundRepository:
    def __init__(self, items: list[FoundItem]) -> None:
        self.items = items

    def list_open_candidates(self, *, category=None, since=None, limit=200):
        return self.items[:limit]


class UnusedLostRepository:
    def get_by_id(self, item_id: int):
        return None


class UnusedResultRepository:
    def save_result(self, result):
        return 1


def _found_item(
    *,
    item_id: int,
    title: str,
    description: str,
    category: str,
    image: str,
    location: str,
    found_at: datetime | None,
) -> FoundItem:
    return FoundItem(
        id=item_id,
        finder_id=8,
        title=title,
        raw_description=description,
        category=category,
        location=location,
        found_at=found_at,
        image_paths=(image,),
    )


@pytest.fixture
def matching_context(tmp_path: Path):
    config = load_config(env={})
    query_time = datetime(2026, 11, 26, 14, 30, tzinfo=UTC)
    query_location = "北区信工楼2层201室"
    found_time = query_time - timedelta(minutes=30)
    records = [
        _found_item(
            item_id=1,
            title="银色保温瓶",
            description="银色不锈钢保温瓶，黑色瓶盖，旁边有一个小杯",
            category="保温瓶",
            image="found_thermos.jpg",
            location="北校区信息工程楼二层201教室",
            found_at=found_time,
        ),
        _found_item(
            item_id=2,
            title="相似保温瓶",
            description="银色不锈钢保温瓶，黑色瓶盖，旁边有一个小杯",
            category="保温瓶",
            image="wrong_context_thermos.jpg",
            location="北校区体育馆",
            found_at=query_time - timedelta(days=6),
        ),
        _found_item(
            item_id=3,
            title="黑色雨伞",
            description="黑色长柄雨伞",
            category="雨伞",
            image="umbrella.jpg",
            location=query_location,
            found_at=found_time,
        ),
        _found_item(
            item_id=4,
            title="练习本",
            description="蓝色封面的练习本",
            category="练习本",
            image="exercise_books.jpg",
            location=query_location,
            found_at=found_time,
        ),
    ]
    image_vectors = {
        "lost_thermos_crop.jpg": (1.0, 0.0),
        "found_thermos.jpg": (1.0, 0.0),
        "wrong_context_thermos.jpg": (1.0, 0.0),
        "umbrella.jpg": (0.0, 1.0),
        "exercise_books.jpg": (0.0, 1.0),
    }
    text_vectors = {
        "银色保温壶，黑色瓶盖，旁边配有一个小杯": (1.0, 0.0),
        records[0].raw_description: (1.0, 0.0),
        records[1].raw_description: (1.0, 0.0),
        records[2].raw_description: (0.0, 1.0),
        records[3].raw_description: (0.0, 1.0),
    }
    service = MatchingService(
        permissions=PermissionService(),
        lost_items=UnusedLostRepository(),
        found_items=InMemoryFoundRepository(records),
        results=UnusedResultRepository(),
        candidate_filter=CandidateFilter(config.matching),
        image_extractor=FakeImageExtractor(image_vectors),
        text_extractor=FakeTextExtractor(text_vectors),
        ranker=CandidateRanker(
            config.matching.weights,
            low_confidence_threshold=config.matching.low_confidence_threshold,
        ),
        explainer=MatchingExplainer(config.matching),
        matching_config=config.matching,
    )
    actor = User(
        id=7,
        username="matcher",
        password_hash="not-used",
        display_name="测试用户",
    )
    base = {
        "category": "保温瓶",
        "location": query_location,
        "lost_at": query_time,
    }
    return service, actor, base


@pytest.mark.parametrize(
    ("mode", "expected_modalities"),
    [
        ("image", {"image_to_image", "image_to_text"}),
        (
            "image_and_text",
            {"image_to_image", "image_to_text", "text_to_image", "text_to_text"},
        ),
        ("text", {"text_to_image", "text_to_text"}),
    ],
)
def test_matching_service_handles_three_lost_input_modes(
    matching_context,
    mode: str,
    expected_modalities: set[str],
) -> None:
    service, actor, common = matching_context
    image_paths = ("lost_thermos_crop.jpg",) if mode != "text" else ()
    raw_text = (
        "银色保温壶，黑色瓶盖，旁边配有一个小杯"
        if mode != "image"
        else ""
    )
    result = service.find_candidates(
        actor,
        MatchQuery(raw_text=raw_text, image_paths=image_paths, **common),
    )

    assert result.model_available is True
    assert result.candidates[0].found_item_id == 1
    assert set(dict(result.candidates[0].breakdown.modality_scores)) == expected_modalities
    assert any("最终排序分" in line for line in result.candidates[0].explanation)
    assert "不代表物品归属判定" in MatchingExplainer().disclaimer()


def test_ranker_renormalizes_when_optional_fields_are_missing() -> None:
    config = load_config(env={})
    ranker = CandidateRanker(config.matching.weights, low_confidence_threshold=0.35)
    breakdown = ScoreBreakdown(normalized_similarity=0.8)

    assert ranker.final_score(breakdown) == pytest.approx(0.8)
    assert ranker.weights_for(breakdown) == (("normalized_similarity", 0.55),)


def test_explainer_skips_category_when_no_category_score_exists() -> None:
    found = FoundItem(finder_id=2, title="保温杯", raw_description="银色保温杯")
    candidate = MatchCandidate(
        found_item_id=1,
        final_score=0.7,
        breakdown=ScoreBreakdown(time_score=0.7, location_score=0.6),
    )

    explanation = MatchingExplainer().explain(
        candidate=candidate,
        found_item=found,
        query=MatchQuery(raw_text="银色保温杯"),
    )

    assert not any("类别" in reason for reason in explanation)


def test_similarity_rejects_zero_vectors_and_scores_campus_hierarchy() -> None:
    similarity = SimilarityCalculator()
    with pytest.raises(ValueError, match="零向量"):
        similarity.cosine_similarity((0.0, 0.0), (1.0, 0.0))
    assert similarity.location_proximity_score(
        "西土城路校区/教三楼/2层/201教室",
        "西土城校区教三楼二层201室",
        radius_km=3.0,
    ) == 1.0


def test_candidate_filter_keeps_missing_time_and_excludes_closed_records(
    matching_context,
) -> None:
    _service, _actor, common = matching_context
    config = load_config(env={})
    candidate_filter = CandidateFilter(config.matching)
    no_time = _found_item(
        item_id=10,
        title="无时间记录",
        description="描述",
        category="其他",
        image="unused.jpg",
        location=None,
        found_at=None,
    )
    no_time.status = FoundItemStatus.AVAILABLE
    closed = _found_item(
        item_id=11,
        title="已归还记录",
        description="描述",
        category="保温瓶",
        image="unused.jpg",
        location=None,
        found_at=common["lost_at"],
    )
    closed.status = FoundItemStatus.RETURNED

    filtered = candidate_filter.filter(
        category="保温瓶",
        location=None,
        lost_at=common["lost_at"],
        candidates=[no_time, closed],
    )
    assert filtered == [no_time]
