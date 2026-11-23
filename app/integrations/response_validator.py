"""LLM 返回结果校验。

LLM 输出属于不可信输入。本模块执行白名单字段校验，拒绝任何涉及所有权判断、
概率判断或未知字段的内容，防止模型输出污染业务流程。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.core.exceptions import LLMResponseError
from app.core.validators import validate_description
from app.models.description import DescriptionSource, StructuredDescription

MAX_TEXT_FIELD_LENGTH = 64
MAX_KEYWORDS = 10
MAX_KEYWORD_LENGTH = 32

ALLOWED_TEXT_FIELDS: tuple[str, ...] = (
    "item_name",
    "category",
    "color",
    "brand",
    "location_hint",
    "event_time_text",
    "condition_note",
)
ALLOWED_FIELDS: frozenset[str] = frozenset((*ALLOWED_TEXT_FIELDS, "keywords"))

FORBIDDEN_FIELDS: frozenset[str] = frozenset(
    {
        "owner",
        "owner_id",
        "user_id",
        "id",
        "is_owner",
        "ownership",
        "ownership_decision",
        "claim",
        "claim_approved",
        "probability",
        "match_probability",
        "confidence_owner",
    }
)


def validate_structured_response(
    payload: Mapping[str, Any],
    *,
    raw_description: str,
) -> StructuredDescription:
    """校验 LLM 返回的结构化字段，并构造 :class:`StructuredDescription`。

    :raises LLMResponseError: 字段未知、包含禁止字段或类型不合法。
    """
    if not isinstance(payload, Mapping):
        raise LLMResponseError("LLM 返回结果必须是 JSON 对象")
    text = validate_description(raw_description)

    forbidden = FORBIDDEN_FIELDS.intersection(payload)
    if forbidden:
        raise LLMResponseError(
            "LLM 返回结果包含禁止字段：" + "、".join(sorted(forbidden))
        )

    unknown = set(payload) - ALLOWED_FIELDS
    if unknown:
        raise LLMResponseError("LLM 返回结果包含未知字段：" + "、".join(sorted(unknown)))

    keywords = _validate_keywords(payload.get("keywords"))
    values = {
        field: _validate_text_field(payload.get(field), field)
        for field in ALLOWED_TEXT_FIELDS
    }

    return StructuredDescription(
        raw_description=text,
        item_name=values["item_name"],
        category=values["category"],
        color=values["color"],
        brand=values["brand"],
        keywords=keywords,
        location_hint=values["location_hint"],
        event_time_text=values["event_time_text"],
        condition_note=values["condition_note"],
        source=DescriptionSource.LLM_ASSISTED,
        requires_user_confirmation=True,
    )


def _validate_text_field(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise LLMResponseError(f"字段 {field} 必须是字符串或 null")
    text = " ".join(value.split())
    if not text:
        return None
    if len(text) > MAX_TEXT_FIELD_LENGTH:
        raise LLMResponseError(f"字段 {field} 超过 {MAX_TEXT_FIELD_LENGTH} 个字符")
    return text


def _validate_keywords(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise LLMResponseError("字段 keywords 必须是字符串数组")
    cleaned: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise LLMResponseError("keywords 中的每一项都必须是字符串")
        keyword = " ".join(item.split())
        if not keyword:
            continue
        if len(keyword) > MAX_KEYWORD_LENGTH:
            raise LLMResponseError(f"关键词超过 {MAX_KEYWORD_LENGTH} 个字符：{keyword}")
        if keyword not in cleaned:
            cleaned.append(keyword)
    if len(cleaned) > MAX_KEYWORDS:
        raise LLMResponseError(f"关键词数量不能超过 {MAX_KEYWORDS} 个")
    return tuple(cleaned)


__all__ = [
    "ALLOWED_FIELDS",
    "ALLOWED_TEXT_FIELDS",
    "FORBIDDEN_FIELDS",
    "validate_structured_response",
]
