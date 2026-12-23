from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class HealthStatus(StrEnum):
    UNKNOWN = "unknown"
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class ProbeMode(StrEnum):
    CONNECTIVITY = "connectivity"
    MODEL = "model"


class ProfileHealthBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: HealthStatus
    checked_at: datetime | None
    latency_ms: int | None
    stale: bool
    revision_outdated: bool
    monitor_enabled: bool
