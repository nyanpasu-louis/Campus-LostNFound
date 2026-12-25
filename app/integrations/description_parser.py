"""自然语言描述结构化。

关键约定：
- 原始描述必须由业务层另存（``LostItem.raw_description``），本模块绝不修改原文；
- LLM 失败、未启用或返回不合法时返回 ``None``，业务层应继续使用原始描述；
- 生成的字段必须标记为“待用户确认”。
"""

from __future__ import annotations

import json

from app.core.exceptions import (
    LLMResponseError,
    LLMUnavailableError,
    ValidationError,
)
from app.core.logger import get_logger
from app.core.validators import validate_description
from app.integrations.llm_client import LLMClient, LLMRequest
from app.integrations.response_validator import (
    ALLOWED_FIELDS,
    validate_structured_response,
)
from app.models.description import StructuredDescription

_logger = get_logger(__name__)

_SYSTEM_PROMPT = (
    "你是校园失物招领系统的描述整理助手。只输出一个 JSON 对象，"
    "不要输出解释、Markdown 代码块或任何多余文字。"
    f"允许的字段只有：{', '.join(sorted(ALLOWED_FIELDS))}。"
    "item_name 是物品名称，category 是类别，color 是颜色，keywords 是外观特征字符串数组，"
    "location_hint 是地点，event_time_text 是原文中的遗失或拾得时间。"
    "无法确定的字段请省略或使用 null。"
    "不得输出所有权、用户身份、匹配概率、置信度或其他判断性字段，"
    "也不要编造原始描述中不存在的信息。"
)


class DescriptionParser:
    """把用户自然语言描述整理为结构化字段。"""

    def __init__(self, llm_client: LLMClient) -> None:
        self._llm = llm_client

    @property
    def is_available(self) -> bool:
        """LLM 是否可用；不可用时业务层直接使用原始描述。"""
        return self._llm.is_configured

    def parse(
        self,
        raw_description: str,
        *,
        allow_llm: bool = True,
    ) -> StructuredDescription | None:
        """解析描述并返回待确认的结构化字段。

        返回 ``None`` 表示未进行结构化处理（离线、用户关闭 LLM 或调用失败），
        调用方必须保留原始描述并继续业务流程。输入校验失败仍抛
        :class:`ValidationError`，由调用方处理用户输入问题。
        """
        text = validate_description(raw_description)
        if not allow_llm or not self._llm.is_configured:
            return None
        try:
            response = self._llm.complete(
                LLMRequest(
                    prompt=f"请把以下失物描述整理为结构化字段：\n{text}",
                    system_prompt=_SYSTEM_PROMPT,
                )
            )
            payload = _extract_json_object(response.text)
            return validate_structured_response(payload, raw_description=text)
        except (LLMUnavailableError, LLMResponseError, ValueError) as exc:
            _logger.warning("LLM 描述整理降级：%s", type(exc).__name__)
            return None

    def parse_or_none(self, raw_description: str) -> StructuredDescription | None:
        """始终不抛网络异常的解析入口（供 UI 直接调用）。"""
        try:
            return self.parse(raw_description)
        except ValidationError:
            raise
        except Exception:  # noqa: BLE001 - 外部服务失败必须降级
            return None


def _extract_json_object(text: str) -> dict[str, object]:
    """从模型输出中提取 JSON 对象，容忍常见的代码块包裹。"""
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise LLMResponseError("LLM 描述整理结果不是合法 JSON") from exc
    if not isinstance(payload, dict):
        raise LLMResponseError("LLM 描述整理结果必须是 JSON 对象")
    return payload


__all__ = ["DescriptionParser"]
