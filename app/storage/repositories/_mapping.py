"""仓储层与领域模型之间的通用映射工具。

本模块只服务于 ``app/storage/repositories``，集中处理以下重复工作：

- SQLite 中时间以 UTC ISO 8601 文本保存；
- 图片路径、结构化描述、日志详情以 JSON 文本保存；
- 用户输入的关键词需要转义 ``LIKE`` 通配符；
- 数据库中的脏数据统一转换为 :class:`StorageError`，不向上层泄漏 ``json`` /
  ``sqlite3`` 细节。
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from app.core.exceptions import AppError, StorageError
from app.models.description import StructuredDescription
from app.utils.time_utils import parse_iso, to_iso


def json_dumps(value: Any) -> str:
    """把 Python 对象序列化为紧凑 JSON 文本（保留中文）。"""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def json_loads(text: str | None, *, default: Any, field: str) -> Any:
    """解析 JSON 列；空值返回 ``default``，损坏数据转 :class:`StorageError`。"""
    if text is None or not str(text).strip():
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError) as exc:
        raise StorageError(
            f"数据库字段 {field} 不是合法 JSON",
            details={"error": str(exc)},
        ) from exc


def datetime_to_text(value: datetime | None) -> str | None:
    """``datetime`` → UTC ISO 8601；``None`` 保持为 ``None``。"""
    return None if value is None else to_iso(value)


def text_to_datetime(value: str | None) -> datetime | None:
    """UTC ISO 8601 → ``datetime``；空值返回 ``None``。"""
    if value is None or not str(value).strip():
        return None
    try:
        return parse_iso(str(value))
    except AppError as exc:
        raise StorageError(
            "数据库中的时间字段格式非法",
            details={"value": str(value), "error": str(exc)},
        ) from exc


def required_datetime(value: str | None, *, field: str) -> datetime:
    """读取 NOT NULL 时间列；缺失时视为数据库损坏。"""
    parsed = text_to_datetime(value)
    if parsed is None:
        raise StorageError(f"数据库字段 {field} 缺失时间值")
    return parsed


def images_to_json(paths: tuple[str, ...]) -> str:
    """图片相对路径元组 → JSON 数组文本。"""
    return json_dumps(list(paths))


def images_from_json(text: str | None) -> tuple[str, ...]:
    """JSON 数组文本 → 图片相对路径元组。"""
    data = json_loads(text, default=[], field="image_paths_json")
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        raise StorageError("数据库中的图片路径字段格式非法")
    return tuple(data)


def structured_to_json(value: StructuredDescription | None) -> str | None:
    """结构化描述 → JSON 文本；``None`` 保存为 SQL NULL。"""
    return None if value is None else json_dumps(value.as_dict())


def structured_from_json(
    text: str | None,
    *,
    raw_description: str,
) -> StructuredDescription | None:
    """JSON 文本 → 结构化描述；原始描述始终以业务列内容为准。"""
    if text is None or not str(text).strip():
        return None
    data = json_loads(text, default=None, field="structured_description_json")
    if not isinstance(data, dict):
        raise StorageError("数据库中的结构化描述字段格式非法")
    payload = dict(data)
    payload["keywords"] = tuple(payload.get("keywords") or ())
    # 原始描述是用户原文，任何时候都不允许被结构化缓存覆盖。
    payload["raw_description"] = raw_description
    try:
        return StructuredDescription(**payload)
    except AppError as exc:
        raise StorageError(
            "数据库中的结构化描述字段不满足模型约束",
            details={"error": str(exc)},
        ) from exc


def like_pattern(value: str) -> str:
    """生成转义后的 ``LIKE`` 模糊匹配模式（配合 ``ESCAPE '\'``）。"""
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def is_unique_violation(error: StorageError) -> bool:
    """判断底层错误是否为 UNIQUE 约束冲突。"""
    message = str(error.details.get("error", "")) or str(error)
    return "UNIQUE constraint failed" in message


__all__ = [
    "datetime_to_text",
    "images_from_json",
    "images_to_json",
    "is_unique_violation",
    "json_dumps",
    "json_loads",
    "like_pattern",
    "required_datetime",
    "structured_from_json",
    "structured_to_json",
    "text_to_datetime",
]
