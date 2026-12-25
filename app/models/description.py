"""LLM 辅助生成的结构化描述模型。

重要约定：
- ``raw_description`` 保存用户原始输入，任何时候都不得被 LLM 结果覆盖；
- 结构化字段只是待用户确认的辅助信息，必须保留 ``requires_user_confirmation``；
- 结构化字段不得包含所有权、相似概率等判断性内容。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

from app.core.exceptions import ValidationError


class DescriptionSource(StrEnum):
    """结构化字段的来源。"""

    USER_RAW = "user_raw"
    LLM_ASSISTED = "llm_assisted"


@dataclass(frozen=True, slots=True)
class StructuredDescription:
    """待用户确认的物品结构化描述。"""

    raw_description: str
    item_name: str | None = None
    category: str | None = None
    color: str | None = None
    brand: str | None = None
    keywords: tuple[str, ...] = ()
    location_hint: str | None = None
    event_time_text: str | None = None
    condition_note: str | None = None
    source: DescriptionSource = DescriptionSource.USER_RAW
    requires_user_confirmation: bool = True
    normalized_description: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.raw_description, str) or not self.raw_description.strip():
            raise ValidationError("结构化描述必须保留原始描述文本")
        if not isinstance(self.keywords, tuple) or not all(
            isinstance(item, str) for item in self.keywords
        ):
            raise ValidationError("keywords 必须是字符串元组")
        if isinstance(self.source, str) and not isinstance(self.source, DescriptionSource):
            object.__setattr__(self, "source", DescriptionSource(self.source))

    def is_empty(self) -> bool:
        """是否没有任何结构化字段（仅有原始描述）。"""
        return not any(
            (
                self.item_name,
                self.category,
                self.color,
                self.brand,
                self.keywords,
                self.location_hint,
                self.event_time_text,
                self.condition_note,
            )
        )

    def as_dict(self) -> dict[str, Any]:
        """导出为可 JSON 序列化的字典。"""
        data = asdict(self)
        data["source"] = self.source.value
        data["keywords"] = list(self.keywords)
        return data


__all__ = ["DescriptionSource", "StructuredDescription"]
