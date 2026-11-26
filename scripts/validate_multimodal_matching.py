"""Run three claimant input modes through the repository's real matching service."""

# The standalone script adds the repository root to sys.path before app imports.
# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from app.ai.candidate_filter import CandidateFilter
from app.ai.feature_cache import FeatureCache
from app.ai.feature_extractor import ImageFeatureExtractor, TextFeatureExtractor
from app.ai.image_processor import ImageProcessor
from app.ai.matching_explainer import MatchingExplainer
from app.ai.model_manager import ChineseClipModelManager
from app.ai.ranking import CandidateRanker
from app.core.config import load_config
from app.core.paths import PROJECT_ROOT
from app.models.found_item import FoundItem
from app.models.matching import MatchQuery, MatchResult
from app.models.user import User
from app.services.matching_service import MatchingService
from app.services.permission_service import PermissionService

FIXTURE_DIR = PROJECT_ROOT / "tests" / "fixtures" / "matching"
DEFAULT_OUTPUT_DIR = Path(tempfile.gettempdir()) / "campus-lost-found-multimodal-validation"
FOUND_DESCRIPTION = "银色不锈钢保温瓶，黑色瓶盖，旁边有一个小杯"
OWNER_DESCRIPTION = "银色保温壶，黑色瓶盖，旁边配有一个小杯"
QUERY_LOCATION = "北区信工楼2层201室"
QUERY_TIME = datetime.fromisoformat("2026-11-26T15:00:00+08:00")


class InMemoryFoundRepository:
    """Small repository substitute so the demo needs no database setup."""

    def __init__(self, records: list[FoundItem]) -> None:
        self._records = records

    def list_open_candidates(self, *, category=None, since=None, limit=200):
        return self._records[:limit]


class UnusedLostRepository:
    def get_by_id(self, item_id: int):
        return None


class UnusedMatchingResultRepository:
    def save_result(self, result: MatchResult) -> int:
        return 1


def _make_query_crop(source: Path, destination: Path) -> Path:
    with Image.open(source) as image:
        image.load()
        width, height = image.size
        crop = image.crop(
            (
                int(width * 0.20),
                int(height * 0.05),
                int(width * 0.62),
                height,
            )
        )
        crop.save(destination, quality=92)
    return destination


def _found_records() -> list[FoundItem]:
    thermos = FIXTURE_DIR / "thermos.jpg"
    umbrella = FIXTURE_DIR / "umbrella.jpg"
    exercise_books = FIXTURE_DIR / "exercise_books.jpg"
    return [
        FoundItem(
            id=101,
            finder_id=2,
            title="银色保温瓶",
            raw_description=FOUND_DESCRIPTION,
            category="保温瓶",
            location="北校区信息工程楼二层201教室",
            found_at=datetime.fromisoformat("2026-11-26T14:30:00+08:00"),
            image_paths=(str(thermos),),
        ),
        # Reusing the same public stock photo here intentionally creates a
        # hard negative whose structured time/place conflict with the query.
        FoundItem(
            id=102,
            finder_id=3,
            title="相似保温瓶（错时错地）",
            raw_description=FOUND_DESCRIPTION,
            category="保温瓶",
            location="北校区体育馆",
            found_at=datetime.fromisoformat("2026-11-20T15:00:00+08:00"),
            image_paths=(str(thermos),),
        ),
        FoundItem(
            id=103,
            finder_id=4,
            title="黑色雨伞",
            raw_description="黑色长柄雨伞，伞面较大",
            category="雨伞",
            location="北校区信息工程楼二层203教室",
            found_at=datetime.fromisoformat("2026-11-26T14:20:00+08:00"),
            image_paths=(str(umbrella),),
        ),
        FoundItem(
            id=104,
            finder_id=5,
            title="练习本",
            raw_description="蓝色封面的学生练习本",
            category="练习本",
            location="北校区图书馆一楼",
            found_at=datetime.fromisoformat("2026-11-26T14:10:00+08:00"),
            image_paths=(str(exercise_books),),
        ),
    ]


def _query_cases(query_image: Path) -> list[tuple[str, MatchQuery, int]]:
    common: dict[str, Any] = {
        "category": "保温瓶",
        "location": QUERY_LOCATION,
        "lost_at": QUERY_TIME,
        "limit": 20,
    }
    return [
        (
            "失主只上传图片",
            MatchQuery(image_paths=(str(query_image),), **common),
            101,
        ),
        (
            "失主上传图片和文字",
            MatchQuery(
                raw_text=OWNER_DESCRIPTION,
                image_paths=(str(query_image),),
                **common,
            ),
            101,
        ),
        (
            "失主只填写文字",
            MatchQuery(raw_text=OWNER_DESCRIPTION, **common),
            101,
        ),
    ]


def _render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 主仓库多模态匹配三场景验证",
        "",
        f"- 时间：{report['run_started_at']} UTC",
        (
            f"- 模型：{report['model_name']}；设备：{report['device']}；"
            f"向量维度：{report['embedding_dimension']}"
        ),
        f"- 权重 SHA-256：`{report['weights_sha256']}`",
        f"- 三种场景总耗时：{report['total_seconds']:.2f}s（包含首轮模型加载和特征提取）",
        (
            f"- 每种情况均对 {report['candidate_count']} 条模拟拾得图文记录排序；"
            "正确候选 ID 为 `101`。"
        ),
        "",
        (
            "拾得记录均包含图片和物品描述。失主的图片与文字分别编码；"
            "只计算实际存在的模态组合。时间、地点、类别单独评分，不拼进 CLIP 文本向量。"
        ),
        "",
        "| 失主输入 | 模型可用模态 | Top-1 ID | 正确项排名 | Top-1 分 | 第二名 | 分差 | 结果 |",
        "|---|---|---:|---:|---:|---|---:|---|",
    ]
    for case in report["cases"]:
        top = case["top_candidates"]
        first, second = top[0], top[1]
        lines.append(
            f"| {case['scenario']} | {', '.join(case['available_modalities']) or '无'} "
            f"| {first['found_item_id']} | {case['expected_rank']} | {first['final_score']:.3f} "
            f"| {second['found_item_id']} | {first['final_score'] - second['final_score']:.3f} "
            f"| {'通过' if case['top1_correct'] else '未通过'} |"
        )
    for case in report["cases"]:
        lines.extend(
            [
                "",
                f"## {case['scenario']}",
                "",
                f"- 输入文字：{case['owner_text'] or '无'}",
                f"- 输入图片：{case['owner_images'] or '无'}",
                f"- 预设正确候选排名：#{case['expected_rank']}",
                "",
                "| 名次 | ID | 拾得记录 | 总分 | 图图 | 图文 | 文图 | 文文 | 正确项 |",
                "|---:|---:|---|---:|---:|---:|---:|---:|:---:|",
            ]
        )
        for candidate in case["top_candidates"]:
            modalities = candidate["modality_scores"]
            values = [
                modalities.get(name)
                for name in (
                    "image_to_image",
                    "image_to_text",
                    "text_to_image",
                    "text_to_text",
                )
            ]

            def format_score(value: float | None) -> str:
                return "—" if value is None else f"{value:.3f}"

            lines.append(
                f"| {candidate['rank']} | {candidate['found_item_id']} | {candidate['title']} "
                f"| {candidate['final_score']:.3f} | {format_score(values[0])} "
                f"| {format_score(values[1])} | {format_score(values[2])} "
                f"| {format_score(values[3])} "
                f"| {'✓' if candidate['is_expected'] else ''} |"
            )
            if candidate["rank"] == 1:
                lines.extend(
                    f"| 依据 | {reason} |  |  |  |  |  |  |  |"
                    for reason in candidate["explanation"]
                )
        lines.append("")
    lines.extend(
        [
            "## 测试边界",
            "",
            (
                "- 这是一组小型合成模拟，用于验证本地主模型接口、成员2的匹配流程"
                "以及三种查询模态能否在主仓库跑通，不代表线上准确率。"
            ),
            (
                "- 正例图片与文字描述来自公开样例；一个错时错地干扰项复用了同一素材图片，"
                "专门检查结构化时间和地点是否能打破模型分数平局。"
            ),
            "- 原始分数、归一化模型分和业务排序分含义不同；业务排序分不表示物品相同概率。",
            (
                "- 这些模拟记录走主仓库 `MatchingService`，候选仓储用内存替身，"
                "因此不要求成员4的数据库仓储实现完成。"
            ),
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--weights",
        type=Path,
        help="模型权重文件；默认使用 config.json 的 ai.model_dir",
    )
    parser.add_argument("--device", choices=("auto", "cpu", "cuda", "mps"), default="auto")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()

    fixture_paths = [
        FIXTURE_DIR / name
        for name in ("thermos.jpg", "umbrella.jpg", "exercise_books.jpg")
    ]
    for path in fixture_paths:
        if not path.is_file():
            raise FileNotFoundError(f"缺少模拟图片：{path}；请查看 {FIXTURE_DIR / 'SOURCES.md'}")
    env = {"CAMPUS_LOST_FOUND_DEVICE": args.device}
    if args.weights is not None:
        weights = args.weights.expanduser().resolve()
        if not weights.is_file():
            raise FileNotFoundError(f"找不到模型权重：{weights}")
        env["CAMPUS_LOST_FOUND_MODEL_DIR"] = str(weights.parent)
    config = load_config(env=env)
    paths = config.resolved_paths()
    manager = ChineseClipModelManager(config.ai, paths)
    cache = FeatureCache(
        Path(tempfile.gettempdir()) / "campus-lost-found-matching-cache",
        model_name=config.ai.model_name,
    ) if config.ai.feature_cache_enabled else None
    image_extractor = ImageFeatureExtractor(
        manager,
        ImageProcessor(
            allowed_formats=config.ai.allowed_image_formats,
            max_size_mb=config.ai.max_image_size_mb,
        ),
        cache,
    )
    text_extractor = TextFeatureExtractor(manager)
    records = _found_records()
    service = MatchingService(
        permissions=PermissionService(),
        lost_items=UnusedLostRepository(),
        found_items=InMemoryFoundRepository(records),
        results=UnusedMatchingResultRepository(),
        candidate_filter=CandidateFilter(config.matching),
        image_extractor=image_extractor,
        text_extractor=text_extractor,
        ranker=CandidateRanker(
            config.matching.weights,
            low_confidence_threshold=config.matching.low_confidence_threshold,
        ),
        explainer=MatchingExplainer(config.matching),
        matching_config=config.matching,
    )
    actor = User(
        id=1,
        username="matching_demo",
        password_hash="not-used-in-demo",
        display_name="模拟失主",
    )

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="campus-matching-") as temp_dir:
        query_image = _make_query_crop(
            FIXTURE_DIR / "thermos.jpg",
            Path(temp_dir) / "lost_thermos_crop.jpg",
        )
        case_reports = []
        for scenario, query, expected_id in _query_cases(query_image):
            result = service.find_candidates(actor, query)
            if not result.model_available:
                raise RuntimeError(
                    "本地模型不可用，无法完成真实模型验证："
                    + "; ".join(result.warnings)
                )
            ranked = []
            for rank, candidate in enumerate(result.candidates, 1):
                found_item = next(
                    item for item in records if item.id == candidate.found_item_id
                )
                ranked.append(
                    {
                        "rank": rank,
                        "found_item_id": candidate.found_item_id,
                        "title": found_item.title,
                        "final_score": candidate.final_score,
                        "modality_scores": dict(candidate.breakdown.modality_scores),
                        "model_similarity": candidate.breakdown.model_similarity,
                        "normalized_similarity": candidate.breakdown.normalized_similarity,
                        "category_score": candidate.breakdown.category_score,
                        "time_score": candidate.breakdown.time_score,
                        "location_score": candidate.breakdown.location_score,
                        "weights": dict(candidate.breakdown.weights),
                        "explanation": list(candidate.explanation),
                        "is_expected": candidate.found_item_id == expected_id,
                    }
                )
            expected_rank = next(
                (entry["rank"] for entry in ranked if entry["found_item_id"] == expected_id),
                None,
            )
            available_modalities = sorted(
                {
                    name
                    for entry in ranked
                    for name in entry["modality_scores"]
                }
            )
            case_reports.append(
                {
                    "scenario": scenario,
                    "owner_text": query.raw_text,
                    "owner_images": [Path(path).name for path in query.image_paths],
                    "available_modalities": available_modalities,
                    "expected_rank": expected_rank,
                    "top1_correct": bool(ranked and ranked[0]["found_item_id"] == expected_id),
                    "top_candidates": ranked,
                    "warnings": list(result.warnings),
                    "model_available": result.model_available,
                }
            )

    weight_path = args.weights.expanduser().resolve() if args.weights else None
    total_seconds = time.perf_counter() - started
    report = {
        "run_started_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "model_name": manager.model_name,
        "device": manager.device,
        "embedding_dimension": manager.embedding_dimension,
        # Keep reports portable and avoid publishing machine-specific paths.
        "weights_file": weight_path.name if weight_path else Path(manager.model_dir).name,
        "weights_sha256": manager.model_revision,
        "total_seconds": total_seconds,
        "candidate_count": len(records),
        "all_scenarios_top1_correct": all(case["top1_correct"] for case in case_reports),
        "cases": case_reports,
    }
    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "results.json"
    markdown_path = output_dir / "report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(_render_markdown(report), encoding="utf-8")

    for case in case_reports:
        first = case["top_candidates"][0]
        second = case["top_candidates"][1]
        print(
            f"{case['scenario']}: top1={first['found_item_id']} "
            f"({first['final_score']:.3f}), expected_rank={case['expected_rank']}, "
            f"margin={first['final_score'] - second['final_score']:.3f}, "
            f"modalities={','.join(case['available_modalities'])}"
        )
    print(
        f"Model: {manager.model_name}, device={manager.device}, "
        f"dimension={manager.embedding_dimension}"
    )
    print(f"Weights SHA-256: {manager.model_revision}")
    print(f"All scenarios top-1 correct: {report['all_scenarios_top1_correct']}")
    print(f"Report: {markdown_path}")
    print(f"JSON: {json_path}")
    return 0 if report["all_scenarios_top1_correct"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
