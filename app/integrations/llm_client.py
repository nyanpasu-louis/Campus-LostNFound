"""LLM API 客户端骨架。

设计原则：
- 云端 LLM 只是辅助模块，未配置或网络失败时不得影响基础业务；
- API Key 只从环境变量读取，禁止写入配置文件或日志；
- 网络请求必须设置超时，并限制重试次数。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from app.core.config import get_env_api_key
from app.core.exceptions import LLMUnavailableError

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import LLMConfig


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """一次 LLM 请求。"""

    prompt: str
    system_prompt: str | None = None
    temperature: float = 0.2
    max_tokens: int = 512


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """LLM 返回的文本与元信息。"""

    text: str
    model: str
    latency_seconds: float | None = None


class LLMClient(Protocol):
    """LLM 客户端协议；测试时可注入假实现。"""

    @property
    def is_configured(self) -> bool:
        """是否具备发起请求的配置与凭据。"""
        ...

    def complete(self, request: LLMRequest) -> LLMResponse:
        ...


class DisabledLLMClient:
    """未配置时使用的空实现，保证系统按离线模式运行。"""

    def __init__(self, reason: str = "云端 LLM 未启用或未配置 API Key") -> None:
        self._reason = reason

    @property
    def is_configured(self) -> bool:
        return False

    @property
    def reason(self) -> str:
        return self._reason

    def complete(self, request: LLMRequest) -> LLMResponse:
        raise LLMUnavailableError(self._reason)


class OpenAICompatibleLLMClient:
    """OpenAI 兼容协议的客户端骨架。

    TODO(成员5)：
    1. 使用 httpx / requests 发起请求，设置连接与读取超时；
    2. 仅对超时、5xx、429 做有限重试（指数退避）；
    3. 记录耗时与状态码，但不记录请求正文中的隐私信息；
    4. 返回内容必须交由 response_validator 校验。
    """

    def __init__(self, config: LLMConfig, *, api_key: str) -> None:
        if not api_key.strip():
            raise LLMUnavailableError("LLM API Key 为空")
        self._config = config
        self._api_key = api_key

    @property
    def is_configured(self) -> bool:
        return self._config.is_remote_ready and bool(self._api_key)

    def complete(self, request: LLMRequest) -> LLMResponse:
        raise NotImplementedError("TODO(成员5)：实现 LLM 网络请求、超时与有限重试")


def create_llm_client(
    config: LLMConfig,
    *,
    env: Mapping[str, str] | None = None,
) -> LLMClient:
    """根据配置创建客户端；不满足条件时返回离线空实现。"""
    api_key = get_env_api_key(config.api_key_env, env=env)
    if not config.enabled:
        return DisabledLLMClient("云端 LLM 未启用")
    if not config.is_remote_ready:
        return DisabledLLMClient("云端 LLM 配置不完整（缺少 base_url 或 model）")
    if api_key is None:
        return DisabledLLMClient(f"未设置环境变量 {config.api_key_env}")
    return OpenAICompatibleLLMClient(config, api_key=api_key)


__all__ = [
    "DisabledLLMClient",
    "LLMClient",
    "LLMRequest",
    "LLMResponse",
    "OpenAICompatibleLLMClient",
    "create_llm_client",
]
