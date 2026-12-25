"""匹配历史仓储测试。"""

from __future__ import annotations

from datetime import UTC, datetime

from app.models.found_item import FoundItem
from app.models.lost_item import LostItem
from app.models.matching import MatchCandidate, MatchQuery, MatchResult, ScoreBreakdown
from app.models.user import User, UserRole
from app.storage.repositories.found_repository import FoundItemRepository
from app.storage.repositories.lost_repository import LostItemRepository
from app.storage.repositories.matching_repository import MatchingResultRepository
from app.storage.repositories.user_repository import UserRepository


def test_matching_history_keeps_top_five_scores_and_explanations(database) -> None:
    users = UserRepository(database)
    owner = users.add(
        User(
            username="history_owner",
            password_hash="!test-hash",
            display_name="查询者",
            role=UserRole.USER,
        )
    )
    lost = LostItemRepository(database).add(
        LostItem(
            owner_id=owner.id,
            title="黑色耳机",
            raw_description="黑色无线耳机，盒面有浅色划痕",
            location="西土城路校区教三楼",
            lost_at=datetime(2026, 12, 20, 8, tzinfo=UTC),
            image_paths=("u1/lost.png",),
        )
    )
    found_repository = FoundItemRepository(database)
    candidates = []
    for number in range(7):
        finder = users.add(
            User(
                username=f"finder_{number}",
                password_hash="!test-hash",
                display_name=f"拾得者{number}",
                role=UserRole.USER,
            )
        )
        found = found_repository.add(
            FoundItem(
                finder_id=finder.id,
                title=f"耳机候选{number}",
                raw_description="教室里捡到一副黑色无线耳机",
                image_paths=(f"u{finder.id}/found.png",),
            )
        )
        score = 0.9 - number * 0.05
        candidates.append(
            MatchCandidate(
                found_item_id=found.id,
                final_score=score,
                breakdown=ScoreBreakdown(
                    model_similarity=0.8 - number * 0.05,
                    normalized_similarity=0.8 - number * 0.05,
                    learned_fusion_score=score,
                    time_score=0.9,
                    location_score=0.7,
                    final_score=score,
                    weights=(("text_to_image", 0.6), ("text_to_text", 0.4)),
                    modality_scores=(("text_to_image", 0.82), ("text_to_text", 0.75)),
                    fusion_contributions=(("text_to_image", 0.49), ("text_to_text", 0.3)),
                ),
                explanation=(f"候选{number}的图文依据", "时间接近"),
            )
        )

    repository = MatchingResultRepository(database, candidate_limit=5)
    result = MatchResult(
        query=MatchQuery(
            lost_item_id=lost.id,
            raw_text=lost.raw_description,
            image_paths=lost.image_paths,
            location=lost.location,
            lost_at=lost.lost_at,
        ),
        candidates=tuple(candidates),
        warnings=("演示提示",),
    )

    run_id = repository.save_result(result)
    history = repository.list_for_lost_item(lost.id, limit=1)

    assert len(history) == 1
    assert history[0].run_id == run_id
    assert [candidate.found_item_id for candidate in history[0].candidates] == [
        candidate.found_item_id for candidate in candidates[:5]
    ]
    assert history[0].warnings == ("演示提示",)
    assert history[0].candidates[0].explanation == ("候选0的图文依据", "时间接近")
    assert history[0].candidates[0].breakdown.weights == (
        ("text_to_image", 0.6),
        ("text_to_text", 0.4),
    )
    assert history[0].candidates[0].breakdown.modality_scores == (
        ("text_to_image", 0.82),
        ("text_to_text", 0.75),
    )
