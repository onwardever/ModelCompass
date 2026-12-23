from uuid import UUID

from fastapi import APIRouter, Header, Query, Response

from app.api import responses as error_responses
from app.api.dependencies import DbSession
from app.core.etag import matches_if_none_match, parse_if_match, set_etag
from app.domain.protocols import ModelProtocol, ModelType
from app.health.service import summary_brief_map
from app.schemas.model_profile import (
    ModelProfileCreate,
    ModelProfileList,
    ModelProfilePatch,
    ModelProfileRead,
    ModelProfileRuntimeConfig,
    ModelProfileSummary,
)
from app.services import model_profiles as profile_service

router = APIRouter(tags=["model profiles"])


@router.get(
    "",
    response_model=ModelProfileList,
    operation_id="listModelProfiles",
    responses=error_responses.VALIDATION,
)
def list_model_profiles(
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=255),
    enabled: bool | None = None,
    model_type: ModelType | None = None,
    protocol: ModelProtocol | None = None,
) -> ModelProfileList:
    records, total = profile_service.list_model_profiles(
        db, page, page_size, keyword, enabled, model_type, protocol
    )
    briefs = summary_brief_map(db, records)
    return ModelProfileList(
        items=[ModelProfileSummary.from_record(record, briefs[record.id]) for record in records],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post(
    "",
    response_model=ModelProfileRead,
    status_code=201,
    operation_id="createModelProfile",
    responses={**error_responses.VALIDATION, **error_responses.CONFLICT},
)
def create_model_profile(
    payload: ModelProfileCreate,
    db: DbSession,
    response: Response,
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9._:-]+$",
    ),
) -> ModelProfileRead:
    record, created = profile_service.create_model_profile(db, payload, idempotency_key)
    set_etag(response, record.revision)
    response.headers["Location"] = f"/model-compass/api/v1/model-profiles/{record.id}"
    response.headers["Idempotency-Replayed"] = str(not created).lower()
    return ModelProfileRead.from_record(record)


@router.get(
    "/{profile_id}",
    response_model=ModelProfileRead,
    operation_id="getModelProfile",
    responses={**error_responses.NOT_FOUND, **error_responses.VALIDATION},
)
def get_model_profile(profile_id: UUID, db: DbSession, response: Response) -> ModelProfileRead:
    record = profile_service.get_model_profile_record(db, str(profile_id))
    set_etag(response, record.revision)
    return ModelProfileRead.from_record(record)


@router.patch(
    "/{profile_id}",
    response_model=ModelProfileRead,
    operation_id="updateModelProfile",
    responses={
        **error_responses.NOT_FOUND,
        **error_responses.VALIDATION,
        **error_responses.PRECONDITION,
    },
)
def update_model_profile(
    profile_id: UUID,
    payload: ModelProfilePatch,
    db: DbSession,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> ModelProfileRead:
    record = profile_service.update_model_profile(
        db, str(profile_id), payload, parse_if_match(if_match)
    )
    set_etag(response, record.revision)
    return ModelProfileRead.from_record(record)


@router.delete(
    "/{profile_id}",
    status_code=204,
    operation_id="deleteModelProfile",
    responses={**error_responses.NOT_FOUND, **error_responses.PRECONDITION},
)
def delete_model_profile(
    profile_id: UUID,
    db: DbSession,
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> Response:
    profile_service.delete_model_profile(db, str(profile_id), parse_if_match(if_match))
    return Response(status_code=204)


@router.get(
    "/{profile_id}/runtime-config",
    response_model=ModelProfileRuntimeConfig,
    operation_id="getModelProfileRuntimeConfig",
    responses={**error_responses.NOT_FOUND, **error_responses.VALIDATION},
)
def get_model_profile_runtime_config(
    profile_id: UUID,
    db: DbSession,
    response: Response,
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
) -> ModelProfileRuntimeConfig | Response:
    record = profile_service.get_model_profile_runtime_config(db, str(profile_id))
    set_etag(response, record.revision)
    if matches_if_none_match(if_none_match, record.revision):
        return Response(status_code=304, headers={"ETag": response.headers["ETag"]})
    return ModelProfileRuntimeConfig.from_record(record)
