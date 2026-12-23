from __future__ import annotations

from typing import Any

from ..models import ModelConfig


def to_openai_kwargs(config: ModelConfig, **overrides: Any) -> dict[str, Any]:
    return config.to_openai_kwargs(**overrides)


def openai_client(config: ModelConfig, **overrides: Any) -> Any:
    return config.openai_client(**overrides)


def async_openai_client(config: ModelConfig, **overrides: Any) -> Any:
    return config.async_openai_client(**overrides)
