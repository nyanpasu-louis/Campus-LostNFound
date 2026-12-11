"""Train and group-cross-validate a small multimodal candidate ranker.

The physical object ID is the label. The same object stays together in each
fold so paired views cannot leak from training into evaluation.
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = REPO_ROOT.parent
sys.path.insert(0, str(REPO_ROOT))

from app.ai.feature_cache import FeatureCache
from app.ai.feature_extractor import ImageFeatureExtractor, TextFeatureExtractor
from app.ai.image_processor import ImageProcessor
from app.ai.modality_fusion import FEATURE_NAMES, ModalityFusionModel
from app.ai.model_manager import ChineseClipModelManager
from app.ai.similarity import SimilarityCalculator
from app.core.config import load_config
from app.core.paths import DEFAULT_WORKSPACE_CLIP_WEIGHTS, PROJECT_ROOT
from scripts.prepare_collected_dataset import (
    DEFAULT_IMAGE_DIR,
    DEFAULT_SOURCE_XLSX,
    prepare_dataset,
)

DEFAULT_MANIFEST = PROJECT_ROOT / "data" / "local_validation" / "collected_items.json"
DEFAULT_MODEL_PATH = PROJECT_ROOT / "data" / "models" / "modality_fusion.json"
DEFAULT_REPORT_PATH = PROJECT_ROOT / "docs" / "reports" / "modality_ranker_validation.md"
DEFAULT_WEIGHTS = DEFAULT_WORKSPACE_CLIP_WEIGHTS
SCENARIOS = ("text_only", "image_text")
WINDOW_HOURS = 168.0


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--source-xlsx", type=Path, default=DEFAULT_SOURCE_XLSX)
    parser.add_argument("--image-dir", type=Path, default=DEFAULT_IMAGE_DIR)
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--device", choices=("auto", "cpu", "cuda", "mps"), default="auto")
    parser.add_argument("--model-output", type=Path, default=DEFAULT_MODEL_PATH)
    parser.add_argument("--report-output", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def _resolve_source_path(value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (WORKSPACE_ROOT / path).resolve()


def _load_manifest(path: Path, source_xlsx: Path, image_dir: Path) -> dict[str, Any]:
    if not path.is_file():
        return prepare_dataset(source_xlsx, image_dir, path)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not manifest.get("items"):
        raise ValueError(f"数据清单为空：{path}")
    return manifest


def _load_vectors(
    items: list[dict[str, Any]],
    weights_path: Path,
    device: str,
) -> tuple[dict[str, tuple[float, ...]], dict[str, tuple[float, ...]], str, str]:
    if not weights_path.is_file():
        raise FileNotFoundError(f"找不到 Chinese-CLIP 权重：{weights_path}")
    env = {
        "CAMPUS_LOST_FOUND_MODEL_DIR": str(weights_path.parent.resolve()),
        "CAMPUS_LOST_FOUND_DEVICE": device,
    }
    config = load_config(env=env)
    paths = config.resolved_paths()
    manager = ChineseClipModelManager(config.ai, paths)
    cache = FeatureCache(
        paths.features_dir / "local_validation",
        model_name=config.ai.model_name,
    )
    image_extractor = ImageFeatureExtractor(
        manager,
        ImageProcessor(
            allowed_formats=config.ai.allowed_image_formats,
            max_size_mb=config.ai.max_image_size_mb,
        ),
        cache,
    )
    text_extractor = TextFeatureExtractor(manager)

    image_keys: list[str] = []
    for item in items:
        for field in ("owner_image_path", "found_image_path"):
            image_path = _resolve_source_path(item[field])
            if not image_path.is_file():
                raise FileNotFoundError(f"数据清单引用的图片不存在：{image_path}")
            image_keys.append(str(image_path))
    unique_image_paths = list(dict.fromkeys(image_keys))
    texts = list(
        dict.fromkeys(
            str(item[field])
            for item in items
            for field in ("owner_text", "found_text")
            if str(item[field]).strip()
        )
    )

    started = time.perf_counter()
    image_vectors = image_extractor.extract_images([Path(value) for value in unique_image_paths])
    text_vectors = text_extractor.extract_texts(texts)
    elapsed = time.perf_counter() - started
    return (
        dict(zip(unique_image_paths, image_vectors, strict=True)),
        dict(zip(texts, text_vectors, strict=True)),
        manager.model_revision or "unknown",
        f"{elapsed:.1f}s",
    )


def _cosine(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _pair_features(
    owner: dict[str, Any],
    found: dict[str, Any],
    scenario: str,
    image_vectors: dict[str, tuple[float, ...]],
    text_vectors: dict[str, tuple[float, ...]],
    similarity: SimilarityCalculator,
) -> tuple[dict[str, float], dict[str, float | None]]:
    owner_text = text_vectors[owner["owner_text"]]
    found_text = text_vectors[found["found_text"]]
    owner_image_path = _resolve_source_path(owner["owner_image_path"])
    found_image_path = _resolve_source_path(found["found_image_path"])
    found_image = image_vectors[str(found_image_path)]

    scores: dict[str, float] = {
        "text_to_image": _cosine(owner_text, found_image),
        "text_to_text": _cosine(owner_text, found_text),
    }
    if scenario == "image_text":
        owner_image = image_vectors[str(owner_image_path)]
        scores["image_to_image"] = _cosine(owner_image, found_image)
        scores["image_to_text"] = _cosine(owner_image, found_text)

    context_scores: dict[str, float | None] = {
        "time_score": similarity.time_proximity_score(
            _parse_time(owner["owner_at"]),
            _parse_time(found["found_at"]),
            window_hours=WINDOW_HOURS,
        ),
        "location_score": similarity.location_proximity_score(
            owner["owner_location"],
            found["found_location"],
            radius_km=0.0,
        ),
    }
    return scores, context_scores


def _feature_row(
    model: ModalityFusionModel,
    modality_scores: dict[str, float],
) -> tuple[float, ...]:
    return model.to_features(modality_scores)


def _baseline_score(
    modality_scores: dict[str, float],
    context_scores: dict[str, float | None],
    *,
    model_score: float | None = None,
) -> float:
    available: list[tuple[float, float]] = []
    model_mean = model_score
    if model_mean is None and modality_scores:
        model_mean = (sum(modality_scores.values()) / len(modality_scores) + 1.0) / 2.0
    if model_mean is not None:
        available.append((model_mean, 0.55))
    if context_scores["time_score"] is not None:
        available.append((float(context_scores["time_score"]), 0.15))
    if context_scores["location_score"] is not None:
        available.append((float(context_scores["location_score"]), 0.15))
    denominator = sum(weight for _score, weight in available)
    return sum(score * weight for score, weight in available) / denominator if denominator else 0.0


def _rank_metrics(
    rows: list[dict[str, Any]], *, score_key: str, k: int = 3
) -> dict[str, float | int]:
    by_query: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_query.setdefault(row["query_id"], []).append(row)
    top1 = 0
    recall_at_k = 0
    reciprocal_rank_sum = 0.0
    for query_rows in by_query.values():
        ranked = sorted(query_rows, key=lambda row: (-row[score_key], row["candidate_id"]))
        rank = next(
            (index for index, row in enumerate(ranked, start=1) if row["label"] == 1),
            None,
        )
        top1 += rank == 1
        recall_at_k += rank is not None and rank <= k
        if rank is not None:
            reciprocal_rank_sum += 1.0 / rank
    count = max(len(by_query), 1)
    return {
        "query_count": len(by_query),
        "candidate_pool_size": max((len(values) for values in by_query.values()), default=0),
        "top1_accuracy": top1 / count,
        f"recall_at_{k}": recall_at_k / count,
        "mrr": reciprocal_rank_sum / count,
    }


def _pair_rows(
    query_items: list[dict[str, Any]],
    candidate_items: list[dict[str, Any]],
    image_vectors: dict[str, tuple[float, ...]],
    text_vectors: dict[str, tuple[float, ...]],
    similarity: SimilarityCalculator,
    model: ModalityFusionModel,
) -> list[dict[str, Any]]:
    rows = []
    for owner in query_items:
        for found in candidate_items:
            for scenario in SCENARIOS:
                modalities, context = _pair_features(
                    owner,
                    found,
                    scenario,
                    image_vectors,
                    text_vectors,
                    similarity,
                )
                rows.append(
                    {
                        "query_id": owner["id"],
                        "candidate_id": found["id"],
                        "scenario": scenario,
                        "label": int(owner["id"] == found["id"]),
                        "features": _feature_row(model, modalities),
                        "context_scores": context,
                        "modality_mean_score": (
                            (sum(modalities.values()) / len(modalities) + 1.0) / 2.0
                            if modalities
                            else None
                        ),
                        "baseline_score": _baseline_score(modalities, context),
                    }
                )
    return rows


def _fit_logistic(
    rows: list[tuple[float, ...]],
    labels: list[int],
    *,
    seed: int,
    epochs: int = 400,
) -> tuple[tuple[float, ...], tuple[float, ...], tuple[float, ...], float]:
    """Legacy pointwise baseline; current experiments use pairwise ranking loss."""
    if not rows or len(rows) != len(labels):
        raise ValueError("训练特征和标签数量不一致或为空")
    feature_count = len(rows[0])
    if any(len(row) != feature_count for row in rows):
        raise ValueError("训练特征维度不一致")
    positive_count = sum(labels)
    negative_count = len(labels) - positive_count
    if not positive_count or not negative_count:
        raise ValueError("训练数据必须同时包含正例和负例")

    means = tuple(sum(row[index] for row in rows) / len(rows) for index in range(feature_count))
    scales = tuple(
        max(
            math.sqrt(sum((row[index] - means[index]) ** 2 for row in rows) / len(rows)),
            1e-8,
        )
        for index in range(feature_count)
    )
    standardized = [
        tuple((value - means[index]) / scales[index] for index, value in enumerate(row))
        for row in rows
    ]
    class_weights = {
        1: len(labels) / (2.0 * positive_count),
        0: len(labels) / (2.0 * negative_count),
    }
    sample_weights = [class_weights[label] for label in labels]
    coefficients = [0.0] * feature_count
    intercept = 0.0
    first_moment = [0.0] * feature_count
    second_moment = [0.0] * feature_count
    intercept_first = 0.0
    intercept_second = 0.0
    learning_rate = 0.05
    regularization = 0.03
    beta_one = 0.9
    beta_two = 0.999
    epsilon = 1e-8
    rng = random.Random(seed)

    for step in range(1, epochs + 1):
        gradient = [0.0] * feature_count
        intercept_gradient = 0.0
        order = list(range(len(labels)))
        rng.shuffle(order)
        for row_index in order:
            features = standardized[row_index]
            logit = max(
                -30.0,
                min(
                    30.0,
                    intercept
                    + sum(
                        value * coefficient
                        for value, coefficient in zip(features, coefficients, strict=True)
                    ),
                ),
            )
            probability = 1.0 / (1.0 + math.exp(-logit))
            error = (probability - labels[row_index]) * sample_weights[row_index]
            intercept_gradient += error
            for index, value in enumerate(features):
                gradient[index] += error * value

        inverse_count = 1.0 / len(labels)
        intercept_gradient *= inverse_count
        for index in range(feature_count):
            gradient[index] = gradient[index] * inverse_count + regularization * coefficients[index]
            first_moment[index] = (
                beta_one * first_moment[index] + (1.0 - beta_one) * gradient[index]
            )
            second_moment[index] = (
                beta_two * second_moment[index] + (1.0 - beta_two) * gradient[index] ** 2
            )
            corrected_first = first_moment[index] / (1.0 - beta_one**step)
            corrected_second = second_moment[index] / (1.0 - beta_two**step)
            coefficients[index] -= (
                learning_rate * corrected_first / (math.sqrt(corrected_second) + epsilon)
            )
        intercept_first = beta_one * intercept_first + (1.0 - beta_one) * intercept_gradient
        intercept_second = beta_two * intercept_second + (1.0 - beta_two) * intercept_gradient**2
        corrected_intercept_first = intercept_first / (1.0 - beta_one**step)
        corrected_intercept_second = intercept_second / (1.0 - beta_two**step)
        intercept -= (
            learning_rate
            * corrected_intercept_first
            / (math.sqrt(corrected_intercept_second) + epsilon)
        )

    return means, scales, tuple(coefficients), intercept


def _predict_logistic(
    rows: list[tuple[float, ...]],
    means: tuple[float, ...],
    scales: tuple[float, ...],
    coefficients: tuple[float, ...],
    intercept: float,
) -> list[float]:
    predictions = []
    for row in rows:
        standardized = tuple(
            (value - means[index]) / scales[index] for index, value in enumerate(row)
        )
        logit = max(
            -30.0,
            min(
                30.0,
                intercept
                + sum(
                    value * coefficient
                    for value, coefficient in zip(standardized, coefficients, strict=True)
                ),
            ),
        )
        predictions.append(1.0 / (1.0 + math.exp(-logit)))
    return predictions


def _fit_pairwise_ranker(
    rows: list[dict[str, Any]],
    *,
    seed: int,
    epochs: int = 500,
) -> tuple[tuple[float, ...], tuple[float, ...], tuple[float, ...], float, int]:
    """Fit a linear ranker with pairwise logistic (RankNet-style) loss."""
    if not rows:
        raise ValueError("排序训练特征不能为空")
    raw_features = [row["features"] for row in rows]
    feature_count = len(raw_features[0])
    if any(len(row) != feature_count for row in raw_features):
        raise ValueError("训练特征维度不一致")
    means = tuple(
        sum(row[index] for row in raw_features) / len(raw_features)
        for index in range(feature_count)
    )
    scales = tuple(
        max(
            math.sqrt(
                sum((row[index] - means[index]) ** 2 for row in raw_features) / len(raw_features)
            ),
            1e-8,
        )
        for index in range(feature_count)
    )

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault((row["query_id"], row["scenario"]), []).append(row)
    preferences: list[tuple[float, ...]] = []
    for group in grouped.values():
        positives = [row for row in group if row["label"] == 1]
        negatives = [row for row in group if row["label"] == 0]
        if len(positives) != 1 or not negatives:
            raise ValueError("每个训练查询必须有一个正例和至少一个负例")
        positive_features = positives[0]["features"]
        for negative_row in negatives:
            negative_features = negative_row["features"]
            preferences.append(
                tuple(
                    (positive_features[index] - negative_features[index]) / scales[index]
                    for index in range(feature_count)
                )
            )
    if not preferences:
        raise ValueError("没有可用的正负排序偏好对")

    coefficients = [0.0] * feature_count
    first_moment = [0.0] * feature_count
    second_moment = [0.0] * feature_count
    learning_rate = 0.05
    regularization = 0.01
    beta_one = 0.9
    beta_two = 0.999
    epsilon = 1e-8
    rng = random.Random(seed)

    for step in range(1, epochs + 1):
        gradient = [0.0] * feature_count
        order = list(range(len(preferences)))
        rng.shuffle(order)
        for pair_index in order:
            difference = preferences[pair_index]
            logit = max(
                -30.0,
                min(
                    30.0,
                    sum(
                        value * coefficient
                        for value, coefficient in zip(difference, coefficients, strict=True)
                    ),
                ),
            )
            error = 1.0 / (1.0 + math.exp(-logit)) - 1.0
            for index, value in enumerate(difference):
                gradient[index] += error * value
        inverse_count = 1.0 / len(preferences)
        for index in range(feature_count):
            gradient[index] = gradient[index] * inverse_count + regularization * coefficients[index]
            first_moment[index] = (
                beta_one * first_moment[index] + (1.0 - beta_one) * gradient[index]
            )
            second_moment[index] = (
                beta_two * second_moment[index] + (1.0 - beta_two) * gradient[index] ** 2
            )
            corrected_first = first_moment[index] / (1.0 - beta_one**step)
            corrected_second = second_moment[index] / (1.0 - beta_two**step)
            coefficients[index] -= (
                learning_rate * corrected_first / (math.sqrt(corrected_second) + epsilon)
            )
    return means, scales, tuple(coefficients), 0.0, len(preferences)


def _evaluate_grouped_cv(
    items: list[dict[str, Any]],
    *,
    image_vectors: dict[str, tuple[float, ...]],
    text_vectors: dict[str, tuple[float, ...]],
    seed: int,
    folds: int,
) -> dict[str, Any]:
    ids = [item["id"] for item in items]
    similarity = SimilarityCalculator()
    dummy_model = ModalityFusionModel(
        means=tuple(0.0 for _ in FEATURE_NAMES),
        scales=tuple(1.0 for _ in FEATURE_NAMES),
        coefficients=tuple(0.0 for _ in FEATURE_NAMES),
        intercept=0.0,
    )
    all_eval: dict[str, dict[str, list[dict[str, Any]]]] = {
        scenario: {
            "baseline": [],
            "learned": [],
            "ai_mean": [],
            "ai_learned": [],
            "context_only": [],
        }
        for scenario in SCENARIOS
    }
    fold_summaries = []
    items_by_id = {item["id"]: item for item in items}
    shuffled_ids = sorted(ids)
    random.Random(seed).shuffle(shuffled_ids)
    test_folds = [shuffled_ids[index::folds] for index in range(folds)]

    for fold_number, fold_ids in enumerate(test_folds, start=1):
        test_ids = set(fold_ids)
        train_ids = set(ids) - test_ids
        train_items = [items_by_id[item_id] for item_id in sorted(train_ids)]
        test_items = [items_by_id[item_id] for item_id in sorted(test_ids)]
        train_rows = _pair_rows(
            train_items,
            train_items,
            image_vectors,
            text_vectors,
            similarity,
            dummy_model,
        )
        test_rows = _pair_rows(
            test_items,
            test_items,
            image_vectors,
            text_vectors,
            similarity,
            dummy_model,
        )
        means, scales, coefficients, intercept, preference_count = _fit_pairwise_ranker(
            train_rows,
            seed=seed + fold_number,
        )
        test_x = [row["features"] for row in test_rows]
        predicted = _predict_logistic(test_x, means, scales, coefficients, intercept)
        for row, score in zip(test_rows, predicted, strict=True):
            full_score = _baseline_score({}, row["context_scores"], model_score=float(score))
            target = {
                "query_id": row["query_id"],
                "candidate_id": row["candidate_id"],
                "label": row["label"],
                "score": full_score,
                "baseline": row["baseline_score"],
                "ai_score": float(score),
                "ai_mean_score": row["modality_mean_score"],
                "context_score": _baseline_score({}, row["context_scores"]),
            }
            all_eval[row["scenario"]]["learned"].append(target)
            all_eval[row["scenario"]]["baseline"].append(target)
            all_eval[row["scenario"]]["ai_learned"].append(target)
            all_eval[row["scenario"]]["ai_mean"].append(target)
            all_eval[row["scenario"]]["context_only"].append(target)
        fold_summaries.append(
            {
                "fold": fold_number,
                "train_objects": len(train_ids),
                "test_objects": len(test_ids),
                "train_pair_rows": len(train_rows),
                "train_preferences": preference_count,
            }
        )

    results = {}
    for scenario in SCENARIOS:
        learned_rows = all_eval[scenario]["learned"]
        baseline_rows = all_eval[scenario]["baseline"]
        results[scenario] = {
            "learned": _rank_metrics(learned_rows, score_key="score"),
            "fixed_weight_baseline": _rank_metrics(baseline_rows, score_key="baseline"),
            "ai_only": {
                "learned": _rank_metrics(learned_rows, score_key="ai_score"),
                "modality_mean_baseline": _rank_metrics(baseline_rows, score_key="ai_mean_score"),
            },
            "synthetic_context_only": _rank_metrics(baseline_rows, score_key="context_score"),
        }
    return {"folds": fold_summaries, "by_scenario": results}


def _fit_final_model(
    items: list[dict[str, Any]],
    image_vectors: dict[str, tuple[float, ...]],
    text_vectors: dict[str, tuple[float, ...]],
    seed: int,
) -> tuple[ModalityFusionModel, dict[str, int]]:
    dummy_model = ModalityFusionModel(
        means=tuple(0.0 for _ in FEATURE_NAMES),
        scales=tuple(1.0 for _ in FEATURE_NAMES),
        coefficients=tuple(0.0 for _ in FEATURE_NAMES),
        intercept=0.0,
    )
    rows = _pair_rows(
        items,
        items,
        image_vectors,
        text_vectors,
        SimilarityCalculator(),
        dummy_model,
    )
    y = [row["label"] for row in rows]
    means, scales, coefficients, intercept, preference_count = _fit_pairwise_ranker(
        rows,
        seed=seed,
    )
    model = ModalityFusionModel(
        means=means,
        scales=scales,
        coefficients=coefficients,
        intercept=intercept,
    )
    return model, {
        "pair_rows": len(rows),
        "positive_rows": sum(y),
        "negative_rows": sum(label == 0 for label in y),
        "pairwise_preferences": preference_count,
    }


def _format_metric(metric: dict[str, float | int]) -> str:
    return (
        f"Top-1 {metric['top1_accuracy']:.3f} / "
        f"Recall@3 {metric['recall_at_3']:.3f} / MRR {metric['mrr']:.3f}"
    )


def _scenario_label(scenario: str) -> str:
    return "失主纯文字" if scenario == "text_only" else "失主图文"


def _render_report(report: dict[str, Any]) -> str:
    item_count = report["training_data"]["unique_objects"]
    lines = [
        "# 多模态排序器训练与分组交叉验证",
        "",
        f"- 运行时间：{report['run_at']}",
        f"- Chinese-CLIP 权重 SHA-256：{report['model']['weights_sha256']}",
        f"- 特征提取耗时：{report['model']['feature_extraction_seconds']}",
        f"- 物品身份数：{item_count}",
        (
            f"- 最终训练配对：{report['training_data']['pair_rows']} 行；"
            f"正例 {report['training_data']['positive_rows']}，"
            f"负例 {report['training_data']['negative_rows']}"
        ),
        (
            f"- 交叉验证：{report['evaluation']['fold_count']} 折，按物品 ID 分组；"
            "同一物品的两张图不会跨训练/测试折。"
        ),
        "- 排序器只学习 Chinese-CLIP 模态相似度及可用性；合成时间地点不参加训练。",
        (
            f"- 正负偏好对数：{report['training_data']['pairwise_preferences']}；"
            "训练目标为 pairwise logistic loss。"
        ),
        "",
        "## 交叉验证结果",
        "",
        "最终排序将 AI 融合分与时间/地点分按配置权重合并。",
        "",
        "| 失主输入 | 固定权重基线 | 训练模态融合 + 固定时间地点 | 查询数 | 每次查询候选数 |",
        "|---|---:|---:|---:|---:|",
    ]
    for scenario in SCENARIOS:
        result = report["evaluation"]["by_scenario"][scenario]
        learned = result["learned"]
        baseline = result["fixed_weight_baseline"]
        lines.append(
            f"| {_scenario_label(scenario)} | {_format_metric(baseline)} | "
            f"{_format_metric(learned)} | {learned['query_count']} | "
            f"{learned['candidate_pool_size']} |"
        )
    lines.extend(
        [
            "",
            "## 图文模态融合单独评估",
            "",
            "下表只看 Chinese-CLIP 模态分数，不含时间和地点：",
            "",
            "| 失主输入 | 各可用模态算术均值 | 训练后的模态融合 |",
            "|---|---:|---:|",
        ]
    )
    for scenario in SCENARIOS:
        result = report["evaluation"]["by_scenario"][scenario]["ai_only"]
        lines.append(
            f"| {_scenario_label(scenario)} | "
            f"{_format_metric(result['modality_mean_baseline'])} | "
            f"{_format_metric(result['learned'])} |"
        )
    lines.extend(
        [
            "",
            "## 合成时间地点的诊断",
            "",
            "时间地点仍在最终排序中按配置固定权重融合，但不参与排序器训练；当前这些字段是模拟的。"
            "仅用模拟时间地点排序的结果如下，说明这批随机字段本身可能很有区分度：",
            "",
            "| 失主输入 | 合成时间地点 Top-1 / Recall@3 / MRR |",
            "|---|---:|",
        ]
    )
    for scenario in SCENARIOS:
        result = report["evaluation"]["by_scenario"][scenario]["synthetic_context_only"]
        lines.append(f"| {_scenario_label(scenario)} | {_format_metric(result)} |")
    lines.extend(
        [
            "",
            "## 数据构造和边界",
            "",
            (
                "- 每行备注扩展成失主文本和拾得文本，"
                "添加业务语境并调整叙述视角，没有凭空补充物品特征。"
            ),
            "- 每组 _01/_02 视作同一件物品的失主照片/拾得照片；这是文件名假设，需要人工复核。",
            (
                "- 遗失/拾得时间和地点由固定随机种子生成，正例的时间和地点相关；"
                "地点来自校内目录，描述粒度有变化。这些不是问卷实际记录。"
            ),
            "- 问卷提交时间只在数据清单中保留作来源信息，没有用于训练或匹配。",
            (
                "- 排序器只学习 Chinese-CLIP 图图、图文、文图、文文相似度及模态可用性；"
                "模拟时间地点不作为学习标签，而是在最终排序中按固定配置权重参与。"
            ),
            (
                "- 评估候选池只包含同一折中的物品，指标来自 40 个物品身份，"
                "不能当作独立的 3200 条样本，也不能据此宣称线上可靠率。"
            ),
            "- 训练分数只用于排序，不是物品相同概率；最终归属由人工核验。",
            "",
            "## 复跑命令",
            "",
            "python scripts/train_modality_ranker.py --weights ..\\项目\\clip_cn_rn50.pt",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    args = _parse_args()
    started = time.perf_counter()
    manifest_path = args.manifest.expanduser().resolve()
    manifest = _load_manifest(manifest_path, args.source_xlsx, args.image_dir)
    items = manifest["items"]
    if len(items) < args.folds:
        raise ValueError(f"交叉验证需要至少 {args.folds} 件物品，当前只有 {len(items)} 件")
    image_vectors, text_vectors, weights_sha256, extraction_time = _load_vectors(
        items,
        args.weights.expanduser().resolve(),
        args.device,
    )
    evaluation = _evaluate_grouped_cv(
        items,
        image_vectors=image_vectors,
        text_vectors=text_vectors,
        seed=args.seed,
        folds=args.folds,
    )
    model, row_counts = _fit_final_model(items, image_vectors, text_vectors, args.seed)
    model_path = args.model_output.expanduser().resolve()
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_payload = {
        "model_version": model.model_version,
        "feature_names": list(FEATURE_NAMES),
        "scaler": {"mean": list(model.means), "scale": list(model.scales)},
        "linear_model": {
            "coefficients": list(model.coefficients),
            "intercept": model.intercept,
            "class_weight": "balanced",
        },
        "training_metadata": {
            "source_workbook": manifest.get("source_workbook"),
            "unique_objects": len(items),
            "pair_rows": row_counts["pair_rows"],
            "positive_rows": row_counts["positive_rows"],
            "negative_rows": row_counts["negative_rows"],
            "pairwise_preferences": row_counts["pairwise_preferences"],
            "synthetic_data": True,
            "seed": args.seed,
            "group_cross_validation_folds": args.folds,
            "weights_sha256": weights_sha256,
        },
    }
    model_path.write_text(
        json.dumps(model_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    total_seconds = time.perf_counter() - started
    report = {
        "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "model": {
            "name": "Chinese-CLIP RN50",
            "weights_sha256": weights_sha256,
            "feature_extraction_seconds": extraction_time,
            "device": args.device,
            "trained_model_path": (
                str(model_path.relative_to(REPO_ROOT))
                if model_path.is_relative_to(REPO_ROOT)
                else model_path.name
            ),
        },
        "training_data": {"unique_objects": len(items), **row_counts},
        "evaluation": {"fold_count": args.folds, **evaluation},
        "runtime_seconds": round(total_seconds, 2),
    }
    report_path = args.report_output.expanduser().resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_render_report(report), encoding="utf-8")
    json_report = report_path.with_suffix(".json")
    json_report.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"训练对象：{len(items)}")
    print(f"图像向量：{len(image_vectors)}；文字向量：{len(text_vectors)}")
    for scenario in SCENARIOS:
        item = evaluation["by_scenario"][scenario]
        print(
            f"{_scenario_label(scenario)}: baseline "
            f"{_format_metric(item['fixed_weight_baseline'])}; "
            f"learned {_format_metric(item['learned'])}"
        )
    print(f"训练排序器：{model_path}")
    print(f"报告：{report_path}")
    print(f"总耗时：{total_seconds:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
