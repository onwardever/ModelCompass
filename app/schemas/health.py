from datetime import UTC, datetime
from typing import Any, Self

from pydantic import Field, field_validator, model_validator

from app.health.probes import is_forbidden_override_key
from app.schemas.common import InputSchema, OutputSchema, TimestampedSchema
from app.schemas.health_common import HealthStatus, ProbeMode
from app.schemas.model_profile import ModelProfileCreate


def as_utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


class DraftHealthCheckRequest(InputSchema):
    config: ModelProfileCreate
    mode: ProbeMode = ProbeMode.MODEL
    timeout_seconds: int | None = Field(default=None, ge=1, le=30)


class HealthProbeResult(OutputSchema):
    mode: ProbeMode
    status: HealthStatus
    latency_ms: int
    http_status: int | None
    error_code: str | None
    message: str
    checked_at: datetime

    @field_validator("checked_at")
    @classmethod
    def normalize_time(cls, value: datetime) -> datetime:
        result = as_utc(value)
        assert result is not None
        return result


class HealthCheckRead(OutputSchema):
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

    @field_validator("started_at", "finished_at")
    @classmethod
    def normalize_time(cls, value: datetime) -> datetime:
        result = as_utc(value)
        assert result is not None
        return result


class HealthCheckList(OutputSchema):
    items: list[HealthCheckRead]
    total: int
    page: int
    page_size: int


class ProfileHealthCheckRequest(InputSchema):
    mode: ProbeMode = ProbeMode.MODEL


class HealthMonitorPatch(InputSchema):
    monitor_enabled: bool | None = None
    interval_seconds: int | None = Field(default=None, ge=30, le=86400)
    timeout_seconds: int | None = Field(default=None, ge=1, le=30)
    failure_threshold: int | None = Field(default=None, ge=1, le=10)
    params_override: dict[str, Any] | None = None

    @field_validator("params_override")
    @classmethod
    def validate_override(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return value
        for key in value:
            if is_forbidden_override_key(key):
                raise ValueError(f"Parameter '{key}' is not allowed in health probe override")
        return value

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("At least one health monitor field is required")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Health monitor fields cannot be null")
        return self


class HealthSummaryRead(TimestampedSchema):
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

    @field_validator("last_checked_at", "last_success_at", "next_check_at")
    @classmethod
    def normalize_optional_time(cls, value: datetime | None) -> datetime | None:
        return as_utc(value)


class HealthOverview(OutputSchema):
    total: int
    healthy: int
    degraded: int
    unhealthy: int
    unknown: int
