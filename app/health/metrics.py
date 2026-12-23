from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.health.service import health_brief
from app.models.entities import ModelProfileRecord
from app.models.health import ModelProfileHealth, ModelProfileHealthCheck
from app.schemas.health_common import HealthStatus


def _labels(profile_id: str, model_type: str, extra: str = "") -> str:
    return f'profile_id="{profile_id}",model_type="{model_type}"' + (f",{extra}" if extra else "")


def _timestamp(value: datetime) -> float:
    return (value.replace(tzinfo=UTC) if value.tzinfo is None else value).timestamp()


def render_metrics(session: Session) -> str:
    rows = session.execute(
        select(ModelProfileHealth, ModelProfileRecord).join(
            ModelProfileRecord, ModelProfileRecord.id == ModelProfileHealth.profile_id
        )
    ).all()
    history_counts = session.execute(
        select(
            ModelProfileHealthCheck.profile_id, ModelProfileHealthCheck.status, func.count()
        ).group_by(ModelProfileHealthCheck.profile_id, ModelProfileHealthCheck.status)
    ).all()
    counts: dict[str, dict[str, int]] = {}
    for profile_id, status, count in history_counts:
        counts.setdefault(profile_id, {})[status] = count

    sections: list[str] = []
    up_lines: list[str] = []
    status_lines: list[str] = []
    stale_lines: list[str] = []
    latency_lines: list[str] = []
    success_lines: list[str] = []
    check_lines: list[str] = []
    total_lines: list[str] = []

    for summary, profile in rows:
        labels = _labels(summary.profile_id, profile.model_type)
        up_lines.append(
            f"modelcompass_profile_up{{{labels}}} {1 if summary.status == 'healthy' else 0}"
        )
        for status in HealthStatus:
            value = 1 if summary.status == status.value else 0
            extra = f'status="{status.value}"'
            status_labels = _labels(summary.profile_id, profile.model_type, extra)
            status_lines.append(f"modelcompass_profile_health_status{{{status_labels}}} {value}")
        brief = health_brief(summary, profile.revision)
        stale_lines.append(
            f"modelcompass_profile_health_stale{{{labels}}} {1 if brief.stale else 0}"
        )
        if summary.last_latency_ms is not None:
            latency = summary.last_latency_ms / 1000
            latency_lines.append(
                f"modelcompass_profile_health_latency_seconds{{{labels}}} {latency:.6f}"
            )
        if summary.last_success_at is not None:
            timestamp = _timestamp(summary.last_success_at)
            success_lines.append(
                f"modelcompass_profile_last_success_timestamp_seconds{{{labels}}} {timestamp:.6f}"
            )
        if summary.last_checked_at is not None:
            timestamp = _timestamp(summary.last_checked_at)
            check_lines.append(
                f"modelcompass_profile_last_check_timestamp_seconds{{{labels}}} {timestamp:.6f}"
            )
        for status in ("healthy", "degraded", "unhealthy"):
            extra = f'status="{status}"'
            total_labels = _labels(summary.profile_id, profile.model_type, extra)
            count = counts.get(summary.profile_id, {}).get(status, 0)
            total_lines.append(f"modelcompass_profile_checks_total{{{total_labels}}} {count}")

    definitions = [
        ("modelcompass_profile_up", "gauge", "Whether the model profile is healthy.", up_lines),
        (
            "modelcompass_profile_health_status",
            "gauge",
            "Profile health status one-hot.",
            status_lines,
        ),
        (
            "modelcompass_profile_health_stale",
            "gauge",
            "Whether the health state is stale.",
            stale_lines,
        ),
        (
            "modelcompass_profile_health_latency_seconds",
            "gauge",
            "Last probe latency in seconds.",
            latency_lines,
        ),
        (
            "modelcompass_profile_last_success_timestamp_seconds",
            "gauge",
            "Last successful probe timestamp.",
            success_lines,
        ),
        (
            "modelcompass_profile_last_check_timestamp_seconds",
            "gauge",
            "Last model probe timestamp.",
            check_lines,
        ),
        (
            "modelcompass_profile_checks_total",
            "counter",
            "Recorded model health history count.",
            total_lines,
        ),
    ]
    for name, kind, help_text, values in definitions:
        sections.append(f"# HELP {name} {help_text}\n# TYPE {name} {kind}\n" + "\n".join(values))
    return "\n".join(sections) + "\n"
