from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _Enum(str, Enum):
    def __str__(self) -> str:
        return str(self.value)


class ModelType(_Enum):
    LLM = "llm"
    MULTIMODAL_LLM = "multimodal_llm"
    EMBEDDING = "embedding"
    RERANK = "rerank"
    ASR = "asr"
    TTS = "tts"


class ModelProtocol(_Enum):
    CHAT_COMPLETIONS = "openai.chat_completions"
    RESPONSES = "openai.responses"
    EMBEDDINGS = "openai.embeddings"
    RERANK = "jina.rerank"
    AUDIO_TRANSCRIPTIONS = "openai.audio_transcriptions"
    AUDIO_SPEECH = "openai.audio_speech"


class AuthType(_Enum):
    BEARER = "bearer"
    NONE = "none"


class HealthStatus(_Enum):
    UNKNOWN = "unknown"
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class ProbeMode(_Enum):
    MODEL = "model"
    CONNECTIVITY = "connectivity"


class _ResponseModel(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class ProfileConnection(_ResponseModel):
    provider: str
    base_url: str
    api_key: str = Field(default="", repr=False)
    auth_type: AuthType = AuthType.BEARER
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: int = 60
    max_retries: int = 2


class ProfileHealthBrief(_ResponseModel):
    status: HealthStatus
    checked_at: datetime | None
    latency_ms: int | None
    stale: bool
    revision_outdated: bool
    monitor_enabled: bool


class ModelConfig(_ResponseModel):
    id: str
    name: str
    description: str | None = None
    model: str
    model_type: ModelType
    protocol: ModelProtocol
    endpoint: str
    connection: ProfileConnection
    default_params: dict[str, Any] = Field(default_factory=dict)
    capabilities: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    revision: int
    created_at: datetime
    updated_at: datetime

    @property
    def upstream_url(self) -> str:
        return f"{self.connection.base_url.rstrip('/')}{self.endpoint}"

    @property
    def auth_headers(self) -> dict[str, str]:
        headers = dict(self.connection.headers)
        has_auth = any(key.lower() == "authorization" for key in headers)
        if (
            self.connection.auth_type == AuthType.BEARER
            and self.connection.api_key
            and not has_auth
        ):
            headers["Authorization"] = f"Bearer {self.connection.api_key}"
        return headers

    def to_openai_kwargs(self, **overrides: Any) -> dict[str, Any]:
        custom_headers = {
            key: value
            for key, value in self.connection.headers.items()
            if key.lower() != "authorization"
        }
        overrides_headers = overrides.pop("default_headers", None) or {}
        custom_headers.update(overrides_headers)
        kwargs: dict[str, Any] = {
            "base_url": self.connection.base_url,
            "api_key": self.connection.api_key or "none",
            "timeout": float(self.connection.timeout_seconds),
            "max_retries": self.connection.max_retries,
            "default_headers": custom_headers,
        }
        kwargs.update(overrides)
        return kwargs

    def openai_client(self, **overrides: Any) -> Any:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise ImportError(
                "openai package is required for openai_client(); install with "
                '`pip install "modelcompass[openai]"`.'
            ) from exc
        return OpenAI(**self.to_openai_kwargs(**overrides))

    def async_openai_client(self, **overrides: Any) -> Any:
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise ImportError(
                "openai package is required for async_openai_client(); install with "
                '`pip install "modelcompass[openai]"`.'
            ) from exc
        return AsyncOpenAI(**self.to_openai_kwargs(**overrides))

    def chat_kwargs(self, **overrides: Any) -> dict[str, Any]:
        params = dict(self.default_params)
        params.update(overrides)
        params["model"] = self.model
        return params

    def embed_kwargs(self, **overrides: Any) -> dict[str, Any]:
        params = dict(self.default_params)
        params.update(overrides)
        params["model"] = self.model
        return params


ModelProfileRuntimeConfig = ModelConfig


class ModelProfile(ModelConfig):
    enabled: bool


class ModelProfileSummary(_ResponseModel):
    id: str
    name: str
    model: str
    model_type: ModelType
    protocol: ModelProtocol
    endpoint: str
    provider: str
    health: ProfileHealthBrief
    enabled: bool
    revision: int
    created_at: datetime
    updated_at: datetime


class ModelProfileList(_ResponseModel):
    items: list[ModelProfileSummary]
    total: int
    page: int
    page_size: int


class HealthProbeResult(_ResponseModel):
    mode: ProbeMode
    status: HealthStatus
    latency_ms: int
    http_status: int | None
    error_code: str | None
    message: str
    checked_at: datetime


class HealthCheckRead(_ResponseModel):
    id: str
    profile_id: str
    trigger_type: str
    mode: ProbeMode
    profile_revision: int
    status: HealthStatus
    started_at: datetime
    finished_at: datetime
    latency_ms: int
    http_status: int | None
    error_code: str | None
    error_message: str | None


class HealthCheckList(_ResponseModel):
    items: list[HealthCheckRead]
    total: int
    page: int
    page_size: int


class HealthSummary(_ResponseModel):
    profile_id: str
    monitor_enabled: bool
    interval_seconds: int
    timeout_seconds: int
    failure_threshold: int
    params_override: dict[str, Any]
    status: HealthStatus
    last_checked_at: datetime | None
    last_success_at: datetime | None
    next_check_at: datetime | None
    last_checked_revision: int | None
    last_latency_ms: int | None
    last_http_status: int | None
    last_error_code: str | None
    last_error_message: str | None
    consecutive_failures: int
    consecutive_successes: int
    health_revision: int
    stale: bool
    revision_outdated: bool
    created_at: datetime
    updated_at: datetime


HealthSummaryRead = HealthSummary


class HealthOverview(_ResponseModel):
    total: int
    healthy: int
    degraded: int
    unhealthy: int
    unknown: int


class ServerHealth(_ResponseModel):
    status: str
    database: str


class RuntimeConfigResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    config: ModelConfig | None
    not_modified: bool
    etag: str | None
    revision: int | None
