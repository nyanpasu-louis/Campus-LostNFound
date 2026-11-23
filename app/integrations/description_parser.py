"""自然语言描述结构化。

关键约定：
- 原始描述必须由业务层另存（``LostItem.raw_description``），本模块绝不修改原文；
- LLM 失败、未启用或返回不合法时返回 ``None``，业务层应继续使用原始描述；
- 生成的字段必须标记为“待用户确认”。
"""

from __future__ import annotations

from app.core.exceptions import ValidationError
from app.core.validators import validate_description
from app.integrations.llm_client import LLMClient
from app.models.description import StructuredDescription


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
        调用方必须保留原始描述并继续业务流程。

        TODO(成员5)：构造受控提示词、调用 LLM、用 response_validator 校验，
        并在此统一处理超时与降级，不允许异常穿透到 UI。
        """
        validate_description(raw_description)
        if not allow_llm or not self._llm.is_configured:
            return None
        raise NotImplementedError("TODO(成员5)：实现 LLM 描述整理与降级处理")

    def parse_or_none(self, raw_description: str) -> StructuredDescription | None:
        """始终不抛网络异常的解析入口（供 UI 直接调用）。"""
        try:
            return self.parse(raw_description)
        except ValidationError:
            raise
        except Exception:  # noqa: BLE001 - 外部服务失败必须降级
            return None


__all__ = ["DescriptionParser"]
