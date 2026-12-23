from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
import respx

BASE = "http://mc.test/model-compass/api/v1"
NOW = "2026-12-23T02:00:00Z"


def connection_dict(**overrides: Any) -> dict[str, Any]:
    base = {
        "provider": "deepseek",
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "sk-secret-123",
        "auth_type": "bearer",
        "headers": {"X-Custom": "1"},
        "timeout_seconds": 45,
        "max_retries": 3,
    }
    base.update(overrides)
    return base


def runtime_dict(pid: str = "p1", revision: int = 1, **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": pid,
        "name": f"Profile {pid}",
        "description": "demo",
        "model": "deepseek-chat",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "endpoint": "/chat/completions",
        "connection": connection_dict(),
        "default_params": {"temperature": 0.2, "max_tokens": 512},
        "capabilities": {"streaming": True},
        "metadata": {"env": "test"},
        "revision": revision,
        "created_at": NOW,
        "updated_at": NOW,
    }
    base.update(overrides)
    return base


def profile_dict(pid: str = "p1", revision: int = 1) -> dict[str, Any]:
    data = runtime_dict(pid, revision)
    data["enabled"] = True
    return data


def summary_dict(pid: str = "p1", revision: int = 1) -> dict[str, Any]:
    return {
        "id": pid,
        "name": f"Profile {pid}",
        "model": "deepseek-chat",
        "model_type": "llm",
        "protocol": "openai.chat_completions",
        "endpoint": "/chat/completions",
        "provider": "deepseek",
        "health": {
            "status": "healthy",
            "checked_at": NOW,
            "latency_ms": 12,
            "stale": False,
            "revision_outdated": False,
            "monitor_enabled": True,
        },
        "enabled": True,
        "revision": revision,
        "created_at": NOW,
        "updated_at": NOW,
    }


def health_summary_dict(pid: str = "p1") -> dict[str, Any]:
    return {
        "profile_id": pid,
        "monitor_enabled": True,
        "interval_seconds": 300,
        "timeout_seconds": 10,
        "failure_threshold": 2,
        "params_override": {},
        "status": "healthy",
        "last_checked_at": NOW,
        "last_success_at": NOW,
        "next_check_at": "2026-12-23T02:05:00Z",
        "last_checked_revision": 1,
        "last_latency_ms": 12,
        "last_http_status": 200,
        "last_error_code": None,
        "last_error_message": None,
        "consecutive_failures": 0,
        "consecutive_successes": 3,
        "health_revision": 2,
        "stale": False,
        "revision_outdated": False,
        "created_at": NOW,
        "updated_at": NOW,
    }


def health_probe_dict() -> dict[str, Any]:
    return {
        "mode": "model",
        "status": "healthy",
        "latency_ms": 20,
        "http_status": 200,
        "error_code": None,
        "message": "Model probe succeeded",
        "checked_at": NOW,
    }


def health_check_dict(pid: str = "p1") -> dict[str, Any]:
    return {
        "id": "chk-1",
        "profile_id": pid,
        "trigger_type": "manual_profile",
        "mode": "model",
        "profile_revision": 1,
        "status": "healthy",
        "started_at": NOW,
        "finished_at": NOW,
        "latency_ms": 20,
        "http_status": 200,
        "error_code": None,
        "error_message": None,
    }


@pytest.fixture
def mock_api() -> Generator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Generator[Any]:
    current = [10_000.0]

    def fake_monotonic() -> float:
        return current[0]

    monkeypatch.setattr("modelcompass.provider._monotonic", fake_monotonic)
    monkeypatch.setattr("modelcompass._client.random.uniform", lambda a, b: 1.0)

    class Clock:
        def advance(self, seconds: float) -> None:
            current[0] += seconds

    yield Clock()
