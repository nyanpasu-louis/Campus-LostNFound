"""桌面端匹配结果、评分明细与带标注评估报告导出。"""

import json
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from app.core.exceptions import AppError
from app.utils.export_utils import export_csv, export_json


def candidate_rows(result, items, *, evaluation=False):
    rows = []
    for rank, candidate in enumerate(result.candidates, start=1):
        item = items[candidate.found_item_id]
        scores = candidate.breakdown
        row = {
            "查询编号": result.query.lost_item_id,
            "匹配时间": result.generated_at.isoformat(),
            "排名": rank,
            "物品编号": item.display_id or item.id,
            "物品名称": item.title,
            "类别": item.category,
            "描述": item.description,
            "拾得地点": item.location,
            "拾得时间": item.found_at.isoformat() if item.found_at else None,
            "模型相似度": scores.model_similarity,
            "归一化相似度": scores.normalized_similarity,
            "最终排序分": candidate.final_score,
            "匹配依据": "；".join(candidate.explanation),
        }
        if evaluation:
            row.update(
                {
                    "模型可用": result.model_available,
                    "降级": result.degraded,
                    "提示": "；".join(result.warnings),
                    "类别分": scores.category_score,
                    "时间分": scores.time_score,
                    "地点分": scores.location_score,
                    "融合分": scores.learned_fusion_score,
                    "权重": dict(scores.weights),
                    "模态分": dict(scores.modality_scores),
                    "融合贡献": dict(scores.fusion_contributions),
                }
            )
        rows.append(row)
    return rows


def _csv_cell(value):
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def save_rows(parent, name, rows):
    if not rows:
        QMessageBox.information(parent, name, "没有可导出的记录。")
        return
    filename, selected = QFileDialog.getSaveFileName(
        parent, "导出" + name, name, "CSV (*.csv);;JSON (*.json)"
    )
    if not filename:
        return
    path = Path(filename)
    if path.suffix.lower() not in (".csv", ".json"):
        path = Path(filename + (".json" if "json" in selected.lower() else ".csv"))
        if (
            path.exists()
            and QMessageBox.question(parent, name, f"覆盖已有文件 {path}？")
            != QMessageBox.StandardButton.Yes
        ):
            return
    try:
        if path.suffix.lower() == ".json":
            export_json(path, rows)
        else:
            export_csv(
                path,
                [{k: _csv_cell(v) for k, v in row.items()} for row in rows],
                fieldnames=dict.fromkeys(k for row in rows for k in row),
            )
    except (AppError, OSError, ValueError) as exc:
        QMessageBox.warning(parent, "导出失败", str(exc))
        return
    parent.statusBar().showMessage(f"已导出 {len(rows)} 条记录至 {path}", 8000)


def export_report(parent):
    path, _ = QFileDialog.getOpenFileName(
        parent,
        "选择 validate_collected_matching.py 生成的评估报告",
        str(parent.runtime.paths.data_dir / "local_validation"),
        "JSON (*.json)",
    )
    if not path:
        return
    try:
        report = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        rows = [
            {"evaluated_at": report.get("evaluated_at"), "scenario": scenario, **metrics}
            for scenario, metrics in report["summary_by_scenario"].items()
        ]
        rows.extend(
            {"evaluated_at": report.get("evaluated_at"), **case} for case in report.get("cases", [])
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        QMessageBox.warning(parent, "读取失败", "请选择包含场景汇总的有效评估报告。")
        return
    save_rows(parent, "评估结果", rows)
