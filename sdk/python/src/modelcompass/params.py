from __future__ import annotations

from typing import Any

from typing_extensions import TypedDict


class ProfileConnectionParams(TypedDict, total=False):
    provider: str
    base_url: str
    api_key: str
    auth_type: str
    headers: dict[str, str]
    timeout_seconds: int
    max_retries: int


class ModelProfileCreateParams(TypedDict, total=False):
    name: str
    description: str | None
    model: str
    model_type: str
    protocol: str
    connection: ProfileConnectionParams
    default_params: dict[str, Any]
    capabilities: dict[str, Any]
    metadata: dict[str, Any]
    enabled: bool


class ModelProfilePatchParams(TypedDict, total=False):
    name: str
    description: str | None
    model: str
    model_type: str
    protocol: str
    connection: ProfileConnectionParams
    default_params: dict[str, Any]
    capabilities: dict[str, Any]
    metadata: dict[str, Any]
    enabled: bool


class HealthMonitorPatchParams(TypedDict, total=False):
    monitor_enabled: bool
    interval_seconds: int
    timeout_seconds: int
    failure_threshold: int
    params_override: dict[str, Any]
