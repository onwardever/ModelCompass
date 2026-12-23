from uuid import UUID

from fastapi import APIRouter, Header, Query, Response

from app.api import responses as error_responses
from app.api.dependencies import DbSession
from app.core.etag import parse_if_match
from app.health import service as health_service
from app.schemas.health import (
    DraftHealthCheckRequest,
    HealthCheckList,
    HealthCheckRead,
    HealthMonitorPatch,
    HealthOverview,
    HealthProbeResult,
    HealthSummaryRead,
    ProfileHealthCheckRequest,
)
from app.schemas.health_common import HealthStatus, ProbeMode

router = APIRouter(tags=["model health"])


@router.post(
    "/health-checks",
    response_model=HealthProbeResult,
    operation_id="testModelProfileDraft",
    responses=error_responses.VALIDATION,
)
def test_model_profile_draft(payload: DraftHealthCheckRequest, db: DbSession) -> HealthProbeResult:
    del db
    return health_service.run_draft_probe(payload.config, payload.mode, payload.timeout_seconds)


@router.get(
    "/health-summary",
    response_model=HealthOverview,
    operation_id="getModelHealthOverview",
)
def get_model_health_overview(db: DbSession) -> HealthOverview:
    return HealthOverview(**health_service.health_overview(db))


@router.get(
    "/{profile_id}/health",
    response_model=HealthSummaryRead,
    operation_id="getModelProfileHealth",
    responses=error_responses.NOT_FOUND,
)
def get_model_profile_health(
    profile_id: UUID, db: DbSession, response: Response
) -> HealthSummaryRead:
    summary, model_summary = health_service.get_health_read(db, str(profile_id))
    response.headers["ETag"] = f'"{model_summary.health_revision}"'
    return summary


@router.patch(
    "/{profile_id}/health-monitor",
    response_model=HealthSummaryRead,
    operation_id="updateModelHealthMonitor",
    responses={
        **error_responses.NOT_FOUND,
        **error_responses.VALIDATION,
        **error_responses.PRECONDITION,
    },
)
def update_model_health_monitor(
    profile_id: UUID,
    payload: HealthMonitorPatch,
    db: DbSession,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> HealthSummaryRead:
    summary, model_summary = health_service.update_monitor_policy(
        db, str(profile_id), payload, parse_if_match(if_match)
    )
    response.headers["ETag"] = f'"{model_summary.health_revision}"'
    return summary


@router.post(
    "/{profile_id}/health-checks",
    response_model=HealthCheckRead,
    operation_id="runModelProfileHealthCheck",
    responses={
        **error_responses.NOT_FOUND,
        **error_responses.CONFLICT,
        **error_responses.VALIDATION,
    },
)
def run_model_profile_health_check(
    profile_id: UUID, payload: ProfileHealthCheckRequest | None = None
) -> HealthCheckRead:
    mode = payload.mode if payload is not None else ProbeMode.MODEL
    record = health_service.run_saved_manual_probe(str(profile_id), mode)
    return HealthCheckRead.model_validate(record)


@router.get(
    "/{profile_id}/health-checks",
    response_model=HealthCheckList,
    operation_id="listModelProfileHealthChecks",
    responses={**error_responses.NOT_FOUND, **error_responses.VALIDATION},
)
def list_model_profile_health_checks(
    profile_id: UUID,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: HealthStatus | None = None,
) -> HealthCheckList:
    records, total = health_service.list_history(db, str(profile_id), page, page_size, status)
    return HealthCheckList(
        items=[HealthCheckRead.model_validate(record) for record in records],
        total=total,
        page=page,
        page_size=page_size,
    )
