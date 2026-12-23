import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.core.database import get_session_factory
from app.core.errors import AppError
from app.core.time import utc_now
from app.domain.protocols import endpoint_for
from app.health.probes import ProbeOutcome, ProbeProfile, run_probe
from app.models.entities import ModelProfileRecord
from app.models.health import ModelProfileHealth, ModelProfileHealthCheck
from app.schemas.health import HealthMonitorPatch, HealthProbeResult, HealthSummaryRead
from app.schemas.health_common import HealthStatus, ProbeMode, ProfileHealthBrief
from app.schemas.model_profile import ModelProfileCreate


def _now_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _as_naive(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def _stale(summary: ModelProfileHealth, now: datetime) -> bool:
    checked = summary.last_checked_at
    if checked is None:
        return True
    checked_utc = checked.replace(tzinfo=UTC) if checked.tzinfo is None else checked
    now_utc = now.astimezone(UTC) if now.tzinfo else now.replace(tzinfo=UTC)
    return checked_utc < now_utc - timedelta(seconds=max(3 * summary.interval_seconds, 600))


def health_brief(summary: ModelProfileHealth, profile_revision: int) -> ProfileHealthBrief:
    now = utc_now()
    return ProfileHealthBrief(
        status=HealthStatus(summary.status),
        checked_at=summary.last_checked_at.replace(tzinfo=UTC)
        if summary.last_checked_at and summary.last_checked_at.tzinfo is None
        else summary.last_checked_at,
        latency_ms=summary.last_latency_ms,
        stale=_stale(summary, now),
        revision_outdated=(
            summary.last_checked_revision is not None
            and summary.last_checked_revision != profile_revision
        ),
        monitor_enabled=summary.monitor_enabled,
    )


def summary_read(summary: ModelProfileHealth, profile_revision: int) -> HealthSummaryRead:
    now = utc_now()
    return HealthSummaryRead(
        profile_id=summary.profile_id,
        monitor_enabled=summary.monitor_enabled,
        interval_seconds=summary.interval_seconds,
        timeout_seconds=summary.timeout_seconds,
        failure_threshold=summary.failure_threshold,
        params_override=summary.params_override,
        status=HealthStatus(summary.status),
        last_checked_at=summary.last_checked_at,
        last_success_at=summary.last_success_at,
        next_check_at=summary.next_check_at,
        last_checked_revision=summary.last_checked_revision,
        last_latency_ms=summary.last_latency_ms,
        last_http_status=summary.last_http_status,
        last_error_code=summary.last_error_code,
        last_error_message=summary.last_error_message,
        consecutive_failures=summary.consecutive_failures,
        consecutive_successes=summary.consecutive_successes,
        health_revision=summary.health_revision,
        stale=_stale(summary, now),
        revision_outdated=(
            summary.last_checked_revision is not None
            and summary.last_checked_revision != profile_revision
        ),
        created_at=summary.created_at,
        updated_at=summary.updated_at,
    )


def new_health_summary(profile: ModelProfileRecord) -> ModelProfileHealth:
    now = _now_naive()
    interval = 300
    offset = uuid.UUID(profile.id).int % max(interval, 1)
    return ModelProfileHealth(
        profile_id=profile.id,
        monitor_enabled=profile.enabled,
        interval_seconds=interval,
        timeout_seconds=10,
        failure_threshold=2,
        params_override={},
        status="unknown",
        next_check_at=now + timedelta(seconds=offset),
        consecutive_failures=0,
        consecutive_successes=0,
        health_revision=1,
        created_at=now,
        updated_at=now,
    )


def ensure_health_summary(session: Session, profile: ModelProfileRecord) -> ModelProfileHealth:
    summary = session.get(ModelProfileHealth, profile.id)
    if summary is None:
        summary = new_health_summary(profile)
        session.add(summary)
        session.flush()
    return summary


def summary_brief_map(
    session: Session, records: list[ModelProfileRecord]
) -> dict[str, ProfileHealthBrief]:
    if not records:
        return {}
    ids = [record.id for record in records]
    summaries = {
        row.profile_id: row
        for row in session.scalars(
            select(ModelProfileHealth).where(ModelProfileHealth.profile_id.in_(ids))
        ).all()
    }
    result: dict[str, ProfileHealthBrief] = {}
    for record in records:
        summary = summaries.get(record.id)
        if summary is not None:
            result[record.id] = health_brief(summary, record.revision)
        else:
            result[record.id] = ProfileHealthBrief(
                status=HealthStatus.UNKNOWN,
                checked_at=None,
                latency_ms=None,
                stale=True,
                revision_outdated=False,
                monitor_enabled=False,
            )
    return result


def get_health(session: Session, profile_id: str) -> tuple[ModelProfileHealth, ModelProfileRecord]:
    profile = session.get(ModelProfileRecord, profile_id)
    if profile is None:
        raise AppError(404, "NOT_FOUND", "Model profile not found.")
    return ensure_health_summary(session, profile), profile


def get_health_read(
    session: Session, profile_id: str
) -> tuple[HealthSummaryRead, ModelProfileHealth]:
    summary, profile = get_health(session, profile_id)
    session.commit()
    session.refresh(summary)
    return summary_read(summary, profile.revision), summary


def update_monitor_policy(
    session: Session,
    profile_id: str,
    payload: HealthMonitorPatch,
    expected_revision: int | None,
) -> tuple[HealthSummaryRead, ModelProfileHealth]:
    profile = session.get(ModelProfileRecord, profile_id)
    if profile is None:
        raise AppError(404, "NOT_FOUND", "Model profile not found.")
    statement = (
        select(ModelProfileHealth)
        .where(ModelProfileHealth.profile_id == profile_id)
        .with_for_update()
    )
    summary = session.scalar(statement) or new_health_summary(profile)
    session.add(summary)
    if expected_revision is not None and summary.health_revision != expected_revision:
        raise AppError(
            412,
            "HEALTH_REVISION_CONFLICT",
            "The health monitor policy was modified by another client.",
            details={"current_health_revision": summary.health_revision},
        )
    changes = payload.model_dump(mode="python", exclude_unset=True)
    for field, value in changes.items():
        setattr(summary, field, value)
    if payload.interval_seconds is not None or payload.monitor_enabled is True:
        summary.next_check_at = _now_naive() + timedelta(seconds=2)
    summary.health_revision += 1
    summary.updated_at = _now_naive()
    session.commit()
    session.refresh(summary)
    return summary_read(summary, profile.revision), summary


def _draft_profile(payload: ModelProfileCreate) -> ProbeProfile:
    return ProbeProfile(
        id="",
        model=payload.model,
        protocol=payload.protocol.value,
        endpoint=endpoint_for(payload.model_type, payload.protocol),
        provider=payload.connection.provider,
        base_url=payload.connection.base_url,
        api_key=payload.connection.api_key,
        auth_type=payload.connection.auth_type.value,
        headers=dict(payload.connection.headers),
        default_params=dict(payload.default_params),
        revision=0,
    )


def run_draft_probe(
    payload: ModelProfileCreate, mode: ProbeMode, timeout: int | None
) -> HealthProbeResult:
    outcome = run_probe(_draft_profile(payload), mode, None, timeout or 10)
    return HealthProbeResult(
        mode=mode,
        status=outcome.status,
        latency_ms=outcome.latency_ms,
        http_status=outcome.http_status,
        error_code=outcome.error_code,
        message=outcome.message,
        checked_at=utc_now(),
    )


def _claim(
    profile_id: str, owner: str, raise_if_busy: bool
) -> tuple[ProbeProfile, dict[str, Any], int] | None:
    factory = get_session_factory()
    with factory() as session:
        profile = session.get(ModelProfileRecord, profile_id)
        if profile is None:
            if raise_if_busy:
                raise AppError(404, "NOT_FOUND", "Model profile not found.")
            return None
        summary = ensure_health_summary(session, profile)
        session.flush()
        now = _now_naive()
        lease_seconds = summary.timeout_seconds + 30
        result = cast(
            CursorResult[Any],
            session.execute(
                update(ModelProfileHealth)
                .where(
                    ModelProfileHealth.profile_id == profile_id,
                    or_(
                        ModelProfileHealth.lease_until.is_(None),
                        ModelProfileHealth.lease_until < now,
                    ),
                )
                .values(
                    lease_owner=owner,
                    lease_until=now + timedelta(seconds=lease_seconds),
                    updated_at=now,
                )
            ),
        )
        session.commit()
        if result.rowcount == 0:
            if raise_if_busy:
                raise AppError(
                    409, "HEALTH_CHECK_IN_PROGRESS", "A health check is already running."
                )
            return None
    with factory() as session:
        current_profile = session.get(ModelProfileRecord, profile_id)
        current_summary = session.get(ModelProfileHealth, profile_id)
        if current_profile is None or current_summary is None:
            return None
        snapshot = ProbeProfile.from_record(current_profile)
        policy = {
            "params_override": dict(current_summary.params_override),
            "timeout_seconds": current_summary.timeout_seconds,
            "interval_seconds": current_summary.interval_seconds,
            "failure_threshold": current_summary.failure_threshold,
            "monitor_enabled": current_summary.monitor_enabled,
        }
        return snapshot, policy, current_profile.revision


def _next_state(
    summary: ModelProfileHealth, outcome: ProbeOutcome, failure_threshold: int
) -> HealthStatus:
    if outcome.severity == "success":
        successes = summary.consecutive_successes + 1
        summary.consecutive_successes = successes
        summary.consecutive_failures = 0
        if summary.status == "unhealthy" and successes < 2:
            return HealthStatus.DEGRADED
        return HealthStatus.HEALTHY
    summary.consecutive_successes = 0
    if outcome.severity == "transient":
        return HealthStatus.DEGRADED
    failures = summary.consecutive_failures + 1
    summary.consecutive_failures = failures
    if outcome.severity == "hard" or failures >= failure_threshold:
        return HealthStatus.UNHEALTHY
    return HealthStatus.DEGRADED


def execute_profile_probe(
    profile_id: str,
    trigger_type: str,
    mode: ProbeMode,
    *,
    owner: str | None = None,
    raise_if_busy: bool = True,
) -> ModelProfileHealthCheck | None:
    owner = owner or f"manual-{uuid.uuid4()}"
    claimed = _claim(profile_id, owner, raise_if_busy)
    if claimed is None:
        return None
    snapshot, policy, profile_revision = claimed
    started = utc_now()
    outcome = run_probe(snapshot, mode, policy["params_override"], policy["timeout_seconds"])
    finished = utc_now()
    factory = get_session_factory()
    with factory() as session:
        summary = session.scalar(
            select(ModelProfileHealth)
            .where(ModelProfileHealth.profile_id == profile_id)
            .with_for_update()
        )
        profile = session.get(ModelProfileRecord, profile_id)
        if summary is None or profile is None or summary.lease_owner != owner:
            return None
        now_naive = _now_naive()
        history_status = outcome.status
        if mode == ProbeMode.MODEL:
            next_status = _next_state(summary, outcome, policy["failure_threshold"])
            history_status = next_status
            summary.status = next_status.value
            summary.last_checked_at = now_naive
            summary.last_checked_revision = profile_revision
            summary.last_latency_ms = outcome.latency_ms
            summary.last_http_status = outcome.http_status
            summary.last_error_code = outcome.error_code
            summary.last_error_message = outcome.message if outcome.error_code else None
            if outcome.severity == "success":
                summary.last_success_at = now_naive
                interval = policy["interval_seconds"]
                summary.next_check_at = now_naive + timedelta(seconds=interval)
            elif outcome.severity == "transient":
                summary.next_check_at = now_naive + timedelta(
                    seconds=max(30, policy["interval_seconds"] // 2)
                )
            else:
                backoff = min(4, 2 ** min(summary.consecutive_failures, 3))
                summary.next_check_at = now_naive + timedelta(
                    seconds=min(86400, policy["interval_seconds"] * backoff)
                )
            if summary.monitor_enabled is False:
                summary.next_check_at = None
        summary.lease_owner = None
        summary.lease_until = None
        summary.updated_at = now_naive
        history = ModelProfileHealthCheck(
            id=str(uuid.uuid4()),
            profile_id=profile_id,
            trigger_type=trigger_type,
            mode=mode.value,
            profile_revision=profile_revision,
            status=history_status.value,
            started_at=_as_naive(started),
            finished_at=_as_naive(finished),
            latency_ms=outcome.latency_ms,
            http_status=outcome.http_status,
            error_code=outcome.error_code,
            error_message=outcome.message if outcome.error_code else None,
        )
        session.add(history)
        session.commit()
        session.refresh(history)
        return history


def run_saved_manual_probe(profile_id: str, mode: ProbeMode) -> ModelProfileHealthCheck:
    record = execute_profile_probe(profile_id, "manual_profile", mode, raise_if_busy=True)
    if record is None:
        raise AppError(404, "NOT_FOUND", "Model profile not found.")
    return record


def list_history(
    session: Session,
    profile_id: str,
    page: int,
    page_size: int,
    status: HealthStatus | None,
) -> tuple[list[ModelProfileHealthCheck], int]:
    get_health(session, profile_id)
    filters = [ModelProfileHealthCheck.profile_id == profile_id]
    if status:
        filters.append(ModelProfileHealthCheck.status == status.value)
    total = (
        session.scalar(select(func.count()).select_from(ModelProfileHealthCheck).where(*filters))
        or 0
    )
    statement = (
        select(ModelProfileHealthCheck)
        .where(*filters)
        .order_by(ModelProfileHealthCheck.started_at.desc(), ModelProfileHealthCheck.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(session.scalars(statement).all()), total


def health_overview(session: Session) -> dict[str, int]:
    rows = session.execute(
        select(ModelProfileHealth.status, func.count()).group_by(ModelProfileHealth.status)
    ).all()
    counts = {status.value: 0 for status in HealthStatus}
    for status, count in rows:
        counts[status] = count
    return {"total": sum(counts.values()), **counts}


def due_profile_ids(session: Session, now: datetime, limit: int) -> list[str]:
    now_naive = _as_naive(now)
    statement = (
        select(ModelProfileHealth.profile_id)
        .join(ModelProfileRecord, ModelProfileRecord.id == ModelProfileHealth.profile_id)
        .where(
            ModelProfileHealth.monitor_enabled.is_(True),
            ModelProfileRecord.enabled.is_(True),
            ModelProfileHealth.next_check_at <= now_naive,
            or_(
                ModelProfileHealth.lease_until.is_(None),
                ModelProfileHealth.lease_until < now_naive,
            ),
        )
        .order_by(ModelProfileHealth.next_check_at)
        .limit(limit)
    )
    return list(session.scalars(statement).all())


def cleanup_old_history(days: int = 14) -> None:
    cutoff = _now_naive() - timedelta(days=days)
    factory = get_session_factory()
    with factory() as session:
        session.execute(
            delete(ModelProfileHealthCheck).where(ModelProfileHealthCheck.started_at < cutoff)
        )
        session.commit()
