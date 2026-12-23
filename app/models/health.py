from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.time import utc_now
from app.models.entities import new_uuid


class ModelProfileHealth(Base):
    __tablename__ = "model_profile_health"
    __table_args__ = (
        CheckConstraint(
            "status IN ('unknown', 'healthy', 'degraded', 'unhealthy')",
            name="ck_profile_health_status",
        ),
        CheckConstraint("interval_seconds BETWEEN 30 AND 86400", name="ck_health_interval"),
        CheckConstraint("timeout_seconds BETWEEN 1 AND 30", name="ck_health_timeout"),
        CheckConstraint("failure_threshold BETWEEN 1 AND 10", name="ck_health_threshold"),
        CheckConstraint("health_revision >= 1", name="ck_health_revision"),
        Index("ix_health_next_check", "monitor_enabled", "next_check_at"),
        {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_bin"},
    )

    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_profiles.id", ondelete="CASCADE"), primary_key=True
    )
    monitor_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    failure_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    params_override: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    last_checked_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    next_check_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    last_checked_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    consecutive_successes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    health_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False, default=utc_now)


class ModelProfileHealthCheck(Base):
    __tablename__ = "model_profile_health_checks"
    __table_args__ = (
        CheckConstraint("mode IN ('connectivity', 'model')", name="ck_health_check_mode"),
        CheckConstraint(
            "status IN ('healthy', 'degraded', 'unhealthy')",
            name="ck_health_check_status",
        ),
        Index("ix_health_checks_profile_time", "profile_id", "started_at"),
        Index("ix_health_checks_status_time", "status", "started_at"),
        {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_bin"},
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("model_profiles.id", ondelete="CASCADE"), nullable=False
    )
    trigger_type: Mapped[str] = mapped_column(String(32), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    profile_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
