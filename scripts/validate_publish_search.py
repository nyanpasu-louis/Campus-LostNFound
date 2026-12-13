"""Run a reproducible publish-persist-search check on an isolated local store."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import load_config
from app.core.paths import PROJECT_ROOT
from app.ui.validation_matching import DEFAULT_FUSION_MODEL, ValidationMatchingRuntime

LOCAL_TZ_TEXT = "+08:00"
FIXTURES = PROJECT_ROOT / "tests" / "fixtures" / "matching"
DEFAULT_WEIGHTS = PROJECT_ROOT.parent / "项目" / "clip_cn_rn50.pt"
DEFAULT_REPORT = PROJECT_ROOT / "docs" / "reports" / "week2_publish_search_validation.json"
DEFAULT_MARKDOWN_REPORT = (
    PROJECT_ROOT / "docs" / "reports" / "week2_publish_search_validation.md"
)
QUERY_TEXT = "银色不锈钢保温瓶，配黑色杯盖"
QUERY_TIME = datetime.fromisoformat("2026-12-11T14:00:00+08:00")
QUERY_LOCATION = "西土城路校区图书馆一层"


def _isolated_config(data_root: Path, model_dir: Path):
    config = load_config(env={})
    paths = replace(
        config.paths,
        data_dir=str(data_root),
        database_file=str(data_root / "database" / "prototype.db"),
        images_dir=str(data_root / "images"),
        features_dir=str(data_root / "features"),
        models_dir=str(data_root / "models"),
        logs_dir=str(data_root / "logs"),
        exports_dir=str(data_root / "exports"),
    )
    ai = replace(config.ai, model_dir=str(model_dir), device="cpu")
    return replace(config, paths=paths, ai=ai)


def _write_manifest(path: Path) -> None:
    items = [
        {
            "id": "DEMO-UMBRELLA",
            "record_id": 1,
            "source_note": "黑色长柄雨伞",
            "found_text": "黑色长柄雨伞，弯曲手柄",
            "found_at": f"2026-12-11T12:30:00{LOCAL_TZ_TEXT}",
            "found_location": "沙河校区公共教学楼一层",
            "found_image_path": str(FIXTURES / "umbrella.jpg"),
        },
        {
            "id": "DEMO-BOOKS",
            "record_id": 2,
            "source_note": "练习本",
            "found_text": "一叠学生练习本，封面有蓝色标题",
            "found_at": f"2026-12-11T11:45:00{LOCAL_TZ_TEXT}",
            "found_location": "西土城路校区教三楼二层",
            "found_image_path": str(FIXTURES / "exercise_books.jpg"),
        },
    ]
    path.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2), encoding="utf-8")


def _rank_number(
    runtime: ValidationMatchingRuntime, *, text: str, image: Path | None, target_id: int
):
    result = runtime.run(
        raw_text=text,
        image_path=str(image) if image is not None else None,
        lost_at=QUERY_TIME,
        location=QUERY_LOCATION,
    )
    for rank, candidate in enumerate(result.candidates, start=1):
        if candidate.found_item_id == target_id:
            target = candidate
            return {
                "rank": rank,
                "top1_id": result.candidates[0].found_item_id,
                "target_id": target_id,
                "target_title": runtime.items_by_id[target_id]["source_note"],
                "target_score": round(target.final_score, 6),
                "modalities": {
                    name: round(score, 6) for name, score in target.breakdown.modality_scores
                },
                "top3": [
                    {
                        "rank": index,
                        "title": runtime.items_by_id[candidate.found_item_id]["source_note"],
                        "score": round(candidate.final_score, 6),
                    }
                    for index, candidate in enumerate(result.candidates[:3], start=1)
                ],
            }
    raise AssertionError("新发布记录未出现在匹配结果中")


def run_validation(weights: Path) -> dict[str, Any]:
    if not weights.is_file():
        raise FileNotFoundError(f"Chinese-CLIP 权重不存在：{weights}")
    isolated_root = PROJECT_ROOT / "data" / "local_validation"
    isolated_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="week2-publish-search-",
        dir=isolated_root,
    ) as directory:
        root = Path(directory)
        manifest = root / "seed_records.json"
        _write_manifest(manifest)
        config = _isolated_config(root / "app_data", weights.parent)
        runtime = ValidationMatchingRuntime(
            config=config,
            manifest_path=manifest,
            fusion_model_path=DEFAULT_FUSION_MODEL,
        )
        published = runtime.publish_found_item(
            title="银色保温瓶",
            description="银色不锈钢保温瓶，配黑色杯盖",
            image_path=FIXTURES / "thermos.jpg",
            found_at=QUERY_TIME,
            location=QUERY_LOCATION,
        )
        target_id = int(published.id)

        scenarios = {
            "失主纯文字": _rank_number(
                runtime,
                text=QUERY_TEXT,
                image=None,
                target_id=target_id,
            ),
            "失主纯图片": _rank_number(
                runtime,
                text="",
                image=FIXTURES / "thermos.jpg",
                target_id=target_id,
            ),
            "失主图文": _rank_number(
                runtime,
                text=QUERY_TEXT,
                image=FIXTURES / "thermos.jpg",
                target_id=target_id,
            ),
        }
        restarted = ValidationMatchingRuntime(
            config=config,
            manifest_path=manifest,
            fusion_model_path=DEFAULT_FUSION_MODEL,
        )
        restored = next(
            (item for item in restarted.found_items if item.id == target_id),
            None,
        )
        if restored is None:
            raise AssertionError("重新启动后未能读取刚发布的记录")
        if any(result["rank"] != 1 for result in scenarios.values()):
            raise AssertionError(f"新发布记录未在三种输入下排第一：{scenarios}")
        return {
            "candidate_count": len(restarted.found_items),
            "published_record": {
                "id": restarted.items_by_id[target_id]["id"],
                "title": restored.title,
                "image_copied_to_local_store": restored.image_paths[0]
                != str((FIXTURES / "thermos.jpg").resolve()),
                "available_after_restart": True,
            },
            "model": "Chinese-CLIP RN50",
            "trained_modality_ranker_loaded": runtime.trained_ranker_loaded,
            "scenarios": scenarios,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--markdown-output", type=Path, default=DEFAULT_MARKDOWN_REPORT)
    args = parser.parse_args()
    result = run_validation(args.weights.expanduser().resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    table_rows = []
    for mode, scenario in result["scenarios"].items():
        modalities = "；".join(
            f"{name} {score:.3f}" for name, score in scenario["modalities"].items()
        )
        table_rows.append(
            f"| {mode} | {scenario['rank']} | {scenario['target_score']:.4f} | "
            f"{modalities} |"
        )
    photo_state = (
        "已保存"
        if result["published_record"]["image_copied_to_local_store"]
        else "未保存"
    )
    restart_state = (
        "已恢复"
        if result["published_record"]["available_after_restart"]
        else "未恢复"
    )
    ranker_state = "已加载" if result["trained_modality_ranker_loaded"] else "固定权重模式"
    markdown = "\n".join(
        [
            "# 发布、持久化与检索流程验证",
            "",
            (
                "本次在隔离的本地 SQLite 数据库中加载 2 条拾得样本，"
                "经桌面发布表单新增银色保温瓶图文记录，"
                "随后执行失主查询并重启运行时读取档案。"
            ),
            "",
            f"- 匹配候选：{result['candidate_count']} 条",
            f"- 本地照片副本：{photo_state}",
            f"- 重启后恢复记录：{restart_state}",
            f"- Chinese-CLIP 模态融合排序器：{ranker_state}",
            "",
            "| 失主输入 | 新发布目标名次 | 目标排序分 | 实际参与的模态分 |",
            "|---|---:|---:|---|",
            *table_rows,
            "",
            (
                "三种输入分别使用纯文字、纯图片、图片加文字。新发布记录均排第 1；"
                "界面展示候选排序、四类可用模态分、时间地点分和逐项解释。"
            ),
            "",
        ]
    )
    args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_output.write_text(markdown, encoding="utf-8")
    print(
        f"新发布记录已在三种失主输入下排第 1；{result['candidate_count']} 条候选；"
        f"排序器已加载：{result['trained_modality_ranker_loaded']}"
    )
    print(f"结果文件：{args.output}")
    print(f"阅读报告：{args.markdown_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
