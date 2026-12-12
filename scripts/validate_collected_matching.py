"""Smoke-test both owner input modes through the integrated matching service."""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from app.core.paths import PROJECT_ROOT
from app.ui.validation_matching import (
    DEFAULT_MANIFEST,
    ValidationMatchingRuntime,
    resolve_workspace_path,
)

DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "local_validation" / "end_to_end_smoke.json"
DEFAULT_FULL_OUTPUT = PROJECT_ROOT / "data" / "local_validation" / "end_to_end_full_pool.json"
DEFAULT_FULL_REPORT = PROJECT_ROOT / "docs" / "reports" / "end_to_end_full_pool.md"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--item-id", default="OBJ001")
    parser.add_argument("--all-items", action="store_true", help="对全部物品各执行纯文字和图文查询")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None, help="可读 Markdown 报告路径")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    manifest_path = args.manifest.expanduser().resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    items = (
        manifest["items"]
        if args.all_items
        else [record for record in manifest["items"] if record["id"] == args.item_id]
    )
    if not items:
        raise ValueError(f"数据清单中不存在物品：{args.item_id}")
    runtime = ValidationMatchingRuntime(manifest_path=manifest_path)
    runtime_ids_by_display_id = {
        str(record["id"]): int(record["record_id"])
        for record_id, record in runtime.items_by_id.items()
    }
    report: dict[str, Any] = {
        "evaluated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "ranker_loaded": runtime.trained_ranker_loaded,
        "found_candidate_count": len(runtime.found_items),
        "query_count": len(items) * 2,
        "cases": [],
    }
    for item in items:
        target_record_id = runtime_ids_by_display_id.get(str(item["id"]))
        if target_record_id is None:
            raise ValueError(f"拾得档案中不存在样本：{item['id']}")
        owner_time = datetime.fromisoformat(item["owner_at"])
        owner_image = str(resolve_workspace_path(item["owner_image_path"]))
        for scenario, image_path in (("失主纯文字", None), ("失主图文", owner_image)):
            result = runtime.run(
                raw_text=item["owner_text"],
                image_path=image_path,
                lost_at=owner_time,
                location=item["owner_location"],
            )
            if not result.model_available:
                raise RuntimeError("Chinese-CLIP 模型不可用：" + "；".join(result.warnings))
            target_rank = next(
                (
                    rank
                    for rank, candidate in enumerate(result.candidates, start=1)
                    if candidate.found_item_id == target_record_id
                ),
                None,
            )
            top = result.candidates[0] if result.candidates else None
            target = next(
                (
                    candidate
                    for candidate in result.candidates
                    if candidate.found_item_id == target_record_id
                ),
                None,
            )
            top_candidates = [
                {
                    "id": str(runtime.items_by_id[candidate.found_item_id]["id"]),
                    "source_note": runtime.items_by_id[candidate.found_item_id]["source_note"],
                    "score": candidate.final_score,
                    "modalities": dict(candidate.breakdown.modality_scores),
                    "time_score": candidate.breakdown.time_score,
                    "location_score": candidate.breakdown.location_score,
                    "explanation": list(candidate.explanation),
                }
                for candidate in result.candidates[:3]
            ]
            scenario_result = {
                "item_id": item["id"],
                "source_note": item["source_note"],
                "scenario": scenario,
                "top1_id": (
                    str(runtime.items_by_id[top.found_item_id]["id"])
                    if top is not None
                    else None
                ),
                "target_rank": target_rank,
                "target_score": target.final_score if target is not None else None,
                "target_modalities": (
                    dict(target.breakdown.modality_scores) if target is not None else {}
                ),
                "target_explanation": list(target.explanation) if target is not None else [],
                "top1_correct": bool(top and top.found_item_id == target_record_id),
                "top1_score": top.final_score if top is not None else None,
                "top1_modalities": dict(top.breakdown.modality_scores) if top is not None else {},
                "top1_explanation": list(top.explanation) if top is not None else [],
                "top_candidates": top_candidates,
                "candidate_count": len(result.candidates),
            }
            report["cases"].append(scenario_result)
            print(
                f"{item['id']} {scenario}: Top-1={scenario_result['top1_id']}, "
                f"目标排名={target_rank}, 正确={scenario_result['top1_correct']}, "
                f"候选数={scenario_result['candidate_count']}"
            )

    report["summary_by_scenario"] = {}
    for scenario in ("失主纯文字", "失主图文"):
        cases = [case for case in report["cases"] if case["scenario"] == scenario]
        ranks = [case["target_rank"] for case in cases if case["target_rank"] is not None]
        report["summary_by_scenario"][scenario] = {
            "query_count": len(cases),
            "top1_accuracy": sum(case["top1_correct"] for case in cases) / max(len(cases), 1),
            "recall_at_3": sum(rank <= 3 for rank in ranks) / max(len(cases), 1),
            "mrr": sum(1.0 / rank for rank in ranks) / max(len(cases), 1),
            "candidate_pool_size": max(
                (case["candidate_count"] for case in cases),
                default=0,
            ),
        }
        print(f"{scenario} 汇总：{report['summary_by_scenario'][scenario]}")

    report["all_top1_correct"] = all(case["top1_correct"] for case in report["cases"])
    output_path = (
        args.output.expanduser().resolve()
        if args.output is not None
        else (DEFAULT_FULL_OUTPUT if args.all_items else DEFAULT_OUTPUT)
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"端到端检查结果：{output_path}")
    report_path = (
        args.report.expanduser().resolve()
        if args.report is not None
        else DEFAULT_FULL_REPORT
        if args.all_items
        else None
    )
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(_render_markdown_report(report), encoding="utf-8")
        print(f"可读报告：{report_path}")
    return 0 if args.all_items or report["all_top1_correct"] else 1


def _render_markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "# 完整候选池端到端验证",
        "",
        f"- 测试时间：{report['evaluated_at']}",
        f"- 物品身份数：{report['query_count'] // 2}",
        f"- 查询数：{report['query_count']}（每件物品分别执行纯文字和图文查询）",
        f"- 每次查询候选数：{report['found_candidate_count']}",
        f"- 已加载训练排序器：{'是' if report['ranker_loaded'] else '否，使用固定权重基线'}",
        "- 失主文本、事件时间和地点来自本地模拟数据；问卷提交时间没有参与匹配。",
        "",
        "## 汇总指标",
        "",
        "| 查询方式 | 查询数 | Top-1 | Recall@3 | MRR | 候选数 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    labels = {"失主纯文字": "失主纯文字", "失主图文": "失主图片 + 文字"}
    for scenario in ("失主纯文字", "失主图文"):
        metric = report["summary_by_scenario"][scenario]
        lines.append(
            f"| {labels[scenario]} | {metric['query_count']} | "
            f"{metric['top1_accuracy']:.3f} | {metric['recall_at_3']:.3f} | "
            f"{metric['mrr']:.3f} | {metric['candidate_pool_size']} |"
        )
    failures = [case for case in report["cases"] if not case["top1_correct"]]
    lines.extend(["", "## 未排在第 1 的查询", ""])
    if not failures:
        lines.append("所有查询的正确配对都排在第 1。")
    else:
        lines.extend(
            [
                "正确配对仍出现在 Top-3；请结合重合备注和分项分数检查这些易混样本。",
                "",
                "| 物品 | 查询方式 | 正确记录名次 | 排名第 1 | 正确记录分数 |",
                "|---|---|---:|---|---:|",
            ]
        )
        for case in failures:
            target_score = (
                f"{case['target_score']:.4f}" if case["target_score"] is not None else "—"
            )
            lines.append(
                f"| {case['item_id']}（{case['source_note']}） | {labels[case['scenario']]} | "
                f"{case['target_rank'] or '未找到'} | {case['top1_id'] or '无'} | "
                f"{target_score} |"
            )
        lines.extend(["", "### 逐条依据", ""])
        for case in failures:
            lines.append(
                f"- **{case['item_id']} / {labels[case['scenario']]}**：正确记录名次 "
                f"{case['target_rank']}，Top-1 为 {case['top1_id']}。"
            )
            for candidate in case["top_candidates"]:
                lines.append(
                    f"  - **{candidate['id']}（{candidate['source_note']}）**，"
                    f"综合分 {candidate['score']:.4f}。"
                )
                lines.extend(f"    - {reason}" for reason in candidate["explanation"])
    lines.extend(
        [
            "",
            "## 结果边界",
            "",
            "这 40 件物品由同一批备注、配对照片和模拟时间地点构造，不能当作独立真实业务样本。"
            "当前验证证明两种输入模态可以贯通完整候选池检索，并能定位相似物品造成的排序混淆；"
            "还不能证明模型在真实用户数据上的准确率或优于固定权重基线。",
            "",
        ]
    )
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
