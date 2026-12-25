"""LLM API 客户端。

设计原则：
- 云端 LLM 只是辅助模块，未配置或网络失败时不得影响基础业务；
- API Key 来自环境变量或桌面加密存储，禁止写入明文配置或日志；
- 网络请求必须设置超时，并限制重试次数。
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from app.core.config import get_env_api_key
from app.core.exceptions import LLMResponseError, LLMUnavailableError
from app.core.logger import get_logger

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from app.core.config import LLMConfig

_logger = get_logger(__name__)

_RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})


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
    """OpenAI 兼容协议的客户端。

    仅使用标准库 ``urllib`` 发起请求，不引入尚未列入依赖声明的第三方 HTTP 库。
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
        """发起一次补全请求；仅对超时、429 与 5xx 做有限重试。"""
        url = self._config.base_url.rstrip("/")
        if not url.endswith("/chat/completions"):
            url = f"{url}/chat/completions"

        messages: list[dict[str, str]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        payload = {
            "model": self._config.model,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
        }

        max_attempts = self._config.max_retries + 1
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            started = time.monotonic()
            try:
                http_request = urllib.request.Request(
                    url, data=body, headers=headers, method="POST"
                )
                # 跳转到其他地址时禁止转发凭据。
                http_request.add_unredirected_header("Authorization", f"Bearer {self._api_key}")
                with urllib.request.urlopen(
                    http_request, timeout=self._config.timeout_seconds
                ) as response:
                    raw = response.read()
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code in _RETRYABLE_STATUS and attempt < max_attempts:
                    _logger.warning(
                        "LLM HTTP %s，第 %s/%s 次尝试后重试",
                        exc.code,
                        attempt,
                        max_attempts,
                    )
                    time.sleep(min(2 ** (attempt - 1), 4))
                    continue
                raise LLMUnavailableError(f"LLM 请求失败：HTTP {exc.code}") from exc
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt < max_attempts:
                    _logger.warning(
                        "LLM 网络异常，第 %s/%s 次尝试后重试：%s",
                        attempt,
                        max_attempts,
                        type(exc).__name__,
                    )
                    time.sleep(min(2 ** (attempt - 1), 4))
                    continue
                raise LLMUnavailableError(
                    f"LLM 服务不可达：{type(exc).__name__}"
                ) from exc

            latency = time.monotonic() - started
            _logger.info(
                "LLM 请求完成：model=%s latency=%.3fs attempts=%s",
                self._config.model,
                latency,
                attempt,
            )
            return _parse_response(raw, model=self._config.model, latency=latency)

        raise LLMUnavailableError("LLM 请求重试次数已用尽") from last_error


def _parse_response(raw: bytes, *, model: str, latency: float) -> LLMResponse:
    """解析 OpenAI 兼容响应；不记录响应正文，避免隐私进入日志。"""
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LLMResponseError("LLM 返回结果不是合法 JSON") from exc
    if not isinstance(payload, dict):
        raise LLMResponseError("LLM 返回结果必须是 JSON 对象")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMResponseError("LLM 返回结果缺少 choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise LLMResponseError("LLM 返回的 choice 必须是对象")
    message = first.get("message")
    if not isinstance(message, dict):
        raise LLMResponseError("LLM 返回的 choice 缺少 message")
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise LLMResponseError("LLM 返回内容为空")
    returned_model = payload.get("model")
    return LLMResponse(
        text=content.strip(),
        model=returned_model if isinstance(returned_model, str) and returned_model else model,
        latency_seconds=latency,
    )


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
