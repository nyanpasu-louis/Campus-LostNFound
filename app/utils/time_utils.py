"""时间处理工具。

全项目统一使用带时区的 UTC ``datetime`` 存储时间，仅在展示层转换为本地时间。
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.exceptions import ValidationError


def utc_now() -> datetime:
    """当前 UTC 时间（带时区）。"""
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    """把 ``datetime`` 统一转换为带时区的 UTC 时间。

    无时区信息的时间按 UTC 解释，避免跨平台时区差异导致排序错误。
    """
    if not isinstance(value, datetime):
        raise ValidationError("时间值必须是 datetime")
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def to_iso(value: datetime) -> str:
    """序列化为 ISO 8601 字符串。"""
    return ensure_utc(value).isoformat()


def parse_iso(value: str) -> datetime:
    """解析 ISO 8601 字符串并转换为 UTC。"""
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(f"无法解析时间：{value!r}") from exc
    return ensure_utc(parsed)


def parse_datetime(value: str | datetime | None) -> datetime | None:
    """宽松解析可选的用户时间输入；空值返回 ``None``。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return ensure_utc(value)
    if not isinstance(value, str):
        raise ValidationError("时间输入必须是字符串或 datetime")
    text = value.strip()
    if not text:
        return None
    return parse_iso(text)


def format_local(value: datetime, fmt: str = "%Y-%m-%d %H:%M") -> str:
    """转换为本机时区后格式化，仅用于界面展示。"""
    return ensure_utc(value).astimezone().strftime(fmt)


__all__ = [
    "ensure_utc",
    "format_local",
    "parse_datetime",
    "parse_iso",
    "to_iso",
    "utc_now",
]
