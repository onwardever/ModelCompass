from __future__ import annotations

from typing import Any

import httpx
import pytest
from openai import AsyncOpenAI, OpenAI
from pydantic import ValidationError as PydanticValidationError

from modelcompass import (
    AuthType,
    HealthRevisionConflictError,
    ModelConfig,
    ModelType,
    RevisionConflictError,
    ValidationError,
)
from modelcompass._client import _retry_delay, resolve_base_url, server_health_url
from modelcompass.integrations.openai import (
    async_openai_client,
    openai_client,
    to_openai_kwargs,
)
from tests.conftest import runtime_dict


def make_config(**overrides: Any) -> ModelConfig:
    return ModelConfig.model_validate(runtime_dict(**overrides))


def test_connection_repr_hides_api_key_and_model_is_frozen() -> None:
    cfg = make_config()
    assert "sk-secret-123" not in repr(cfg)
    assert "sk-secret-123" not in repr(cfg.connection)
    assert cfg.connection.api_key == "sk-secret-123"
    assert str(ModelType.LLM) == "llm"
    with pytest.raises(PydanticValidationError):
        cfg.model = "changed"  # type: ignore[misc]


def test_upstream_url_and_auth_headers() -> None:
    cfg = make_config(connection=runtime_dict()["connection"] | {"base_url": "https://x.test/v1/"})
    assert cfg.upstream_url == "https://x.test/v1/chat/completions"
    headers = cfg.auth_headers
    assert headers["Authorization"] == "Bearer sk-secret-123"
    assert headers["X-Custom"] == "1"

    none_auth = make_config(connection=runtime_dict()["connection"] | {"auth_type": "none"})
    assert "Authorization" not in none_auth.auth_headers

    custom = make_config(
        connection=runtime_dict()["connection"] | {"headers": {"authorization": "CustomToken xyz"}}
    )
    assert custom.auth_headers["authorization"] == "CustomToken xyz"
    assert "Authorization" not in custom.auth_headers


def test_openai_kwargs_and_clients() -> None:
    cfg = make_config()
    kwargs = cfg.to_openai_kwargs(timeout=3)
    assert kwargs["base_url"] == "https://api.deepseek.com/v1"
    assert kwargs["api_key"] == "sk-secret-123"
    assert kwargs["timeout"] == 3
    assert kwargs["max_retries"] == 3
    assert "temperature" not in kwargs
    assert kwargs["default_headers"] == {"X-Custom": "1"}

    custom = cfg.to_openai_kwargs(default_headers={"X-Extra": "2"})
    assert custom["default_headers"] == {"X-Custom": "1", "X-Extra": "2"}

    no_auth = make_config(
        connection=runtime_dict()["connection"] | {"auth_type": "none", "api_key": ""}
    )
    assert no_auth.to_openai_kwargs()["api_key"] == "none"

    client = cfg.openai_client()
    assert isinstance(client, OpenAI)
    aclient = async_openai_client(cfg)
    assert isinstance(aclient, AsyncOpenAI)
    assert isinstance(openai_client(cfg), OpenAI)
    assert to_openai_kwargs(cfg)["api_key"] == "sk-secret-123"


def test_chat_and_embed_kwargs_pin_model_and_do_not_mutate() -> None:
    cfg = make_config(default_params={"model": "bad", "temperature": 0.1})
    kwargs = cfg.chat_kwargs(temperature=0.9, top_p=0.8)
    assert kwargs == {"model": "deepseek-chat", "temperature": 0.9, "top_p": 0.8}
    ekwargs = cfg.embed_kwargs()
    assert ekwargs["model"] == "deepseek-chat"
    assert cfg.default_params == {"model": "bad", "temperature": 0.1}
    assert AuthType.BEARER.value == "bearer"


def test_exception_properties() -> None:
    rev_err = RevisionConflictError(
        "conflict",
        status_code=412,
        code="REVISION_CONFLICT",
        details={"current_revision": 7},
    )
    assert rev_err.current_revision == 7
    assert rev_err.current_health_revision is None
    assert rev_err.request_id is None

    h_err = HealthRevisionConflictError(
        "hconflict",
        status_code=412,
        code="HEALTH_REVISION_CONFLICT",
        details={"current_health_revision": 4},
    )
    assert h_err.current_health_revision == 4

    no_details = RevisionConflictError("x", status_code=412, code="REVISION_CONFLICT", details=None)
    assert no_details.current_revision is None

    v_err = ValidationError(
        "bad", status_code=422, code="VALIDATION_ERROR", details={"errors": [{"loc": ["body"]}]}
    )
    assert v_err.errors == [{"loc": ["body"]}]
    v_empty = ValidationError(
        "bad", status_code=422, code="VALIDATION_ERROR", details={"errors": "x"}
    )
    assert v_empty.errors == []
    assert v_empty.body is None


def test_retry_delay_and_url_helpers() -> None:
    resp_ms = httpx.Response(429, headers={"Retry-After-Ms": "250"})
    assert _retry_delay(resp_ms, 0) == 0.25

    resp_sec = httpx.Response(429, headers={"Retry-After": "3"})
    assert _retry_delay(resp_sec, 0) == 3.0

    resp_big = httpx.Response(429, headers={"Retry-After": "999"})
    assert 0.5 * 0.5 <= _retry_delay(resp_big, 1) <= 5.0

    resp_bad = httpx.Response(429, headers={"Retry-After": "abc"})
    assert _retry_delay(resp_bad, 0) > 0

    assert resolve_base_url(None).endswith("/model-compass/api/v1/")
    assert resolve_base_url("http://x.test/base/").endswith("/base/")
    assert (
        server_health_url("http://x.test/model-compass/api/v1/")
        == "http://x.test/model-compass/healthz"
    )
    assert server_health_url("http://x.test/api/v1") == "http://x.test/healthz"
    with pytest.raises(ValueError):
        resolve_base_url("ftp://invalid")
