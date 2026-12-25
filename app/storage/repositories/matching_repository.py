"""匹配运行与候选结果仓储。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.core.exceptions import NotFoundError, ValidationError
from app.models.matching import MatchCandidate, MatchQuery, MatchResult, ScoreBreakdown
from app.storage.repositories._mapping import (
    datetime_to_text,
    images_from_json,
    json_dumps,
    json_loads,
    required_datetime,
    structured_from_json,
    text_to_datetime,
)

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.storage.database import Database


class MatchingResultRepository:
    """保存每次匹配运行及前若干名候选的可解释分数。"""

    def __init__(
        self,
        database: Database,
        *,
        model_name: str = "Chinese-CLIP RN50",
        candidate_limit: int = 5,
    ) -> None:
        if candidate_limit < 1:
            raise ValueError("candidate_limit 必须大于 0")
        self._database = database
        self._model_name = model_name
        self._candidate_limit = candidate_limit

    def save_result(self, result: MatchResult) -> int:
        """保存匹配运行和最多 ``candidate_limit`` 条候选，返回运行 ID。"""
        lost_item_id = result.query.lost_item_id
        if lost_item_id is None:
            raise ValidationError("只有关联已保存失主记录的结果可以持久化")
        lost_item = self._database.query_one(
            "SELECT id FROM lost_items WHERE deleted_at IS NULL AND id = ?",
            (lost_item_id,),
        )
        if lost_item is None:
            raise NotFoundError(f"失主记录不存在：{lost_item_id}")

        with self._database.transaction():
            run_id = self._database.execute_insert(
                "INSERT INTO matching_runs "
                "(lost_item_id, model_name, model_available, degraded, warnings_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    lost_item_id,
                    self._model_name,
                    int(result.model_available),
                    int(result.degraded),
                    json_dumps(list(result.warnings)),
                    datetime_to_text(result.generated_at),
                ),
            )
            for rank_position, candidate in enumerate(
                result.top(self._candidate_limit),
                start=1,
            ):
                breakdown = candidate.breakdown
                explanation = json_dumps(
                    {
                        "explanation": list(candidate.explanation),
                        "breakdown": breakdown.as_dict(),
                    }
                )
                self._database.execute(
                    "INSERT INTO matching_candidates ("
                    "run_id, found_item_id, rank_position, final_score, model_similarity, "
                    "normalized_similarity, category_score, time_score, location_score, "
                    "explanation_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        candidate.found_item_id,
                        rank_position,
                        candidate.final_score,
                        breakdown.model_similarity,
                        breakdown.normalized_similarity or 0.0,
                        breakdown.category_score or 0.0,
                        breakdown.time_score or 0.0,
                        breakdown.location_score or 0.0,
                        explanation,
                    ),
                )
        return run_id

    def list_for_lost_item(self, lost_item_id: int, *, limit: int = 10) -> list[MatchResult]:
        """读取失主记录最近的匹配运行，按时间倒序返回。"""
        lost = self._database.query_one(
            "SELECT raw_description, structured_description_json, image_paths_json, "
            "category, location, lost_at "
            "FROM lost_items WHERE deleted_at IS NULL AND id = ?",
            (lost_item_id,),
        )
        if lost is None:
            return []
        runs = self._database.query_all(
            "SELECT id, model_available, warnings_json, created_at FROM matching_runs "
            "WHERE lost_item_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
            (lost_item_id, max(1, min(int(limit), 100))),
        )
        raw = lost["raw_description"] or ""
        fields = structured_from_json(lost["structured_description_json"], raw_description=raw)
        if fields and not fields.requires_user_confirmation:
            raw = fields.normalized_description or raw
        query = MatchQuery(
            lost_item_id=lost_item_id,
            raw_text=raw,
            image_paths=images_from_json(lost["image_paths_json"]),
            category=lost["category"],
            location=lost["location"],
            lost_at=text_to_datetime(lost["lost_at"]),
            limit=1000,
        )
        return [self._load_run(query, run) for run in runs]

    def delete_for_lost_item(self, lost_item_id: int) -> None:
        """删除某条失主记录的匹配历史。"""
        self._database.execute("DELETE FROM matching_runs WHERE lost_item_id = ?", (lost_item_id,))

    def _load_run(self, query: MatchQuery, run: Any) -> MatchResult:
        rows = self._database.query_all(
            "SELECT found_item_id, final_score, model_similarity, normalized_similarity, "
            "category_score, time_score, location_score, explanation_json "
            "FROM matching_candidates WHERE run_id = ? ORDER BY rank_position, id",
            (int(run["id"]),),
        )
        candidates: list[MatchCandidate] = []
        for row in rows:
            details = json_loads(
                row["explanation_json"],
                default={},
                field="matching_candidates.explanation_json",
            )
            details = details if isinstance(details, (dict, list)) else {}
            raw_breakdown = details.get("breakdown") if isinstance(details, dict) else None
            if isinstance(raw_breakdown, dict):
                breakdown = self._breakdown_from_dict(raw_breakdown)
            else:
                breakdown = ScoreBreakdown(
                    model_similarity=row["model_similarity"],
                    normalized_similarity=float(row["normalized_similarity"]),
                    category_score=float(row["category_score"]),
                    time_score=float(row["time_score"]),
                    location_score=float(row["location_score"]),
                    final_score=float(row["final_score"]),
                )
            raw_explanation = (
                details.get("explanation", []) if isinstance(details, dict) else details
            )
            explanation = tuple(str(line) for line in raw_explanation) if isinstance(
                raw_explanation, list
            ) else ()
            candidates.append(
                MatchCandidate(
                    found_item_id=int(row["found_item_id"]),
                    final_score=float(row["final_score"]),
                    breakdown=breakdown,
                    explanation=explanation,
                )
            )

        warnings = json_loads(
            run["warnings_json"],
            default=[],
            field="matching_runs.warnings_json",
        )
        return MatchResult(
            query=query,
            candidates=tuple(candidates),
            model_available=bool(run["model_available"]),
            generated_at=required_datetime(run["created_at"], field="matching_runs.created_at"),
            warnings=(
                tuple(str(warning) for warning in warnings)
                if isinstance(warnings, list)
                else ()
            ),
            run_id=int(run["id"]),
        )

    @staticmethod
    def _breakdown_from_dict(value: dict[str, Any]) -> ScoreBreakdown:
        def pairs(key: str) -> tuple[tuple[str, float], ...]:
            raw = value.get(key, {})
            if not isinstance(raw, dict):
                return ()
            return tuple((str(name), float(score)) for name, score in raw.items())

        return ScoreBreakdown(
            model_similarity=value.get("model_similarity"),
            normalized_similarity=value.get("normalized_similarity"),
            learned_fusion_score=value.get("learned_fusion_score"),
            category_score=value.get("category_score"),
            time_score=value.get("time_score"),
            location_score=value.get("location_score"),
            final_score=float(value.get("final_score", 0.0)),
            weights=pairs("weights"),
            modality_scores=pairs("modality_scores"),
            fusion_contributions=pairs("fusion_contributions"),
        )


__all__ = ["MatchingResultRepository"]
