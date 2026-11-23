"""API 集成层测试：离线降级与输出校验。"""

from __future__ import annotations

import pytest
from app.core.config import LLMConfig
from app.core.exceptions import LLMResponseError, LLMUnavailableError, ValidationError
from app.integrations.description_parser import DescriptionParser
from app.integrations.llm_client import (
    DisabledLLMClient,
    LLMRequest,
    create_llm_client,
)
from app.integrations.response_validator import validate_structured_response
from app.models.description import DescriptionSource


def make_llm_config(**overrides: object) -> LLMConfig:
    values: dict[str, object] = {
        "enabled": False,
        "provider": "openai-compatible",
        "base_url": "",
        "model": "",
        "api_key_env": "TEST_LLM_KEY",
        "timeout_seconds": 5.0,
        "max_retries": 1,
        "temperature": 0.2,
    }
    values.update(overrides)
    return LLMConfig(**values)  # type: ignore[arg-type]


def test_disabled_client_always_raises() -> None:
    client = DisabledLLMClient()
    assert client.is_configured is False
    with pytest.raises(LLMUnavailableError):
        client.complete(LLMRequest(prompt="hello"))


def test_factory_returns_disabled_without_api_key() -> None:
    config = make_llm_config(
        enabled=True,
        base_url="https://example.invalid/v1",
        model="demo",
    )
    client = create_llm_client(config, env={})
    assert isinstance(client, DisabledLLMClient)


def test_parser_falls_back_to_raw_description_offline() -> None:
    parser = DescriptionParser(DisabledLLMClient())
    assert parser.parse("黑色长柄雨伞") is None
    with pytest.raises(ValidationError):
        parser.parse("   ")


def test_validator_rejects_ownership_fields() -> None:
    with pytest.raises(LLMResponseError):
        validate_structured_response({"owner": "alice"}, raw_description="黑色雨伞")


def test_validator_rejects_unknown_fields() -> None:
    with pytest.raises(LLMResponseError):
        validate_structured_response({"foo": "bar"}, raw_description="黑色雨伞")


def test_validator_accepts_safe_fields() -> None:
    description = validate_structured_response(
        {"category": "雨伞", "keywords": ["黑色", "长柄", "黑色"]},
        raw_description="黑色长柄雨伞",
    )
    assert description.category == "雨伞"
    assert description.keywords == ("黑色", "长柄")
    assert description.source is DescriptionSource.LLM_ASSISTED
    assert description.requires_user_confirmation is True
    assert description.raw_description == "黑色长柄雨伞"
