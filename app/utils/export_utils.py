"""导出工具。

提供与业务无关的 JSON / CSV 导出能力。具体导出哪些字段、如何脱敏，
由业务服务层（成员5 负责的导出流程）决定。
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from app.core.exceptions import FileStorageError


def export_json(
    destination: str | Path,
    records: Iterable[Mapping[str, Any]],
    *,
    ensure_ascii: bool = False,
) -> Path:
    """把记录写入 UTF-8 JSON 文件，返回目标路径。"""
    target = Path(destination)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = [dict(record) for record in records]
        target.write_text(
            json.dumps(payload, ensure_ascii=ensure_ascii, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise FileStorageError(f"导出 JSON 失败：{target}") from exc
    return target


def export_csv(
    destination: str | Path,
    records: Iterable[Mapping[str, Any]],
    *,
    fieldnames: Iterable[str] | None = None,
) -> Path:
    """把记录写入 UTF-8 CSV 文件，返回目标路径。

    使用 ``newline=""`` 以避免 Windows 上出现多余空行。
    """
    target = Path(destination)
    rows = [dict(record) for record in records]
    columns = list(fieldnames) if fieldnames is not None else list(rows[0].keys()) if rows else []
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
    except OSError as exc:
        raise FileStorageError(f"导出 CSV 失败：{target}") from exc
    return target


__all__ = ["export_csv", "export_json"]
