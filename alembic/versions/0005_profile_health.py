"""Add model profile health summaries and check history.

Revision ID: 0005_profile_health
Revises: 0004_model_profiles
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import mysql

from alembic import op

revision: str = "0005_profile_health"
down_revision: str | None = "0004_model_profiles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_profile_health",
        sa.Column("profile_id", sa.String(36), nullable=False),
        sa.Column("monitor_enabled", sa.Boolean(), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("failure_threshold", sa.Integer(), nullable=False),
        sa.Column("params_override", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("last_checked_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("last_success_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("next_check_at", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("last_checked_revision", sa.Integer(), nullable=True),
        sa.Column("last_latency_ms", sa.Integer(), nullable=True),
        sa.Column("last_http_status", sa.Integer(), nullable=True),
        sa.Column("last_error_code", sa.String(64), nullable=True),
        sa.Column("last_error_message", sa.String(500), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("consecutive_successes", sa.Integer(), nullable=False),
        sa.Column("lease_owner", sa.String(128), nullable=True),
        sa.Column("lease_until", mysql.DATETIME(fsp=6), nullable=True),
        sa.Column("health_revision", sa.Integer(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["model_profiles.id"],
            name="fk_profile_health_profile",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("profile_id", name="pk_model_profile_health"),
        sa.CheckConstraint(
            "status IN ('unknown', 'healthy', 'degraded', 'unhealthy')",
            name="ck_profile_health_status",
        ),
        sa.CheckConstraint("interval_seconds BETWEEN 30 AND 86400", name="ck_health_interval"),
        sa.CheckConstraint("timeout_seconds BETWEEN 1 AND 30", name="ck_health_timeout"),
        sa.CheckConstraint("failure_threshold BETWEEN 1 AND 10", name="ck_health_threshold"),
        sa.CheckConstraint("health_revision >= 1", name="ck_health_revision"),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_bin",
    )
    op.create_index(
        "ix_health_next_check", "model_profile_health", ["monitor_enabled", "next_check_at"]
    )
    op.create_table(
        "model_profile_health_checks",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("profile_id", sa.String(36), nullable=False),
        sa.Column("trigger_type", sa.String(32), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("profile_revision", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("started_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("finished_at", mysql.DATETIME(fsp=6), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.String(500), nullable=True),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["model_profiles.id"],
            name="fk_health_checks_profile",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_model_profile_health_checks"),
        sa.CheckConstraint("mode IN ('connectivity', 'model')", name="ck_health_check_mode"),
        sa.CheckConstraint(
            "status IN ('healthy', 'degraded', 'unhealthy')", name="ck_health_check_status"
        ),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_bin",
    )
    op.create_index(
        "ix_health_checks_profile_time", "model_profile_health_checks", ["profile_id", "started_at"]
    )
    op.create_index(
        "ix_health_checks_status_time", "model_profile_health_checks", ["status", "started_at"]
    )
    op.execute(
        """
        INSERT INTO model_profile_health (
            profile_id, monitor_enabled, interval_seconds, timeout_seconds, failure_threshold,
            params_override, status, next_check_at, consecutive_failures, consecutive_successes,
            health_revision, created_at, updated_at
        )
        SELECT
            id, enabled, 300, 10, 2, '{}', 'unknown',
            DATE_ADD(UTC_TIMESTAMP(6), INTERVAL (ABS(CRC32(id)) % 300) SECOND),
            0, 0, 1, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6)
        FROM model_profiles
        """
    )


def downgrade() -> None:
    op.drop_table("model_profile_health_checks")
    op.drop_table("model_profile_health")
