import hashlib
import json

from pydantic import ValidationError
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.time import utc_now
from app.domain.protocols import ModelProtocol, ModelType, endpoint_for
from app.models.entities import ModelProfileRecord
from app.schemas.model_profile import (
    ModelProfileCreate,
    ModelProfilePatch,
    ProfileConnection,
)


def get_model_profile_record(
    session: Session, profile_id: str, *, for_update: bool = False
) -> ModelProfileRecord:
    statement = select(ModelProfileRecord).where(ModelProfileRecord.id == profile_id)
    if for_update:
        statement = statement.with_for_update()
    record = session.scalar(statement)
    if record is None:
        raise AppError(404, "NOT_FOUND", "Model profile not found.")
    return record


def check_revision(record: ModelProfileRecord, expected_revision: int | None) -> None:
    if expected_revision is not None and record.revision != expected_revision:
        raise AppError(
            412,
            "REVISION_CONFLICT",
            "The model profile was modified by another client.",
            details={"current_revision": record.revision},
        )


def list_model_profiles(
    session: Session,
    page: int,
    page_size: int,
    keyword: str | None,
    enabled: bool | None,
    model_type: ModelType | None,
    protocol: ModelProtocol | None,
) -> tuple[list[ModelProfileRecord], int]:
    filters: list[ColumnElement[bool]] = []
    if keyword:
        pattern = f"%{keyword}%"
        filters.append(
            ModelProfileRecord.name.like(pattern)
            | ModelProfileRecord.model.like(pattern)
            | ModelProfileRecord.provider.like(pattern)
        )
    if enabled is not None:
        filters.append(ModelProfileRecord.enabled == enabled)
    if model_type:
        filters.append(ModelProfileRecord.model_type == model_type.value)
    if protocol:
        filters.append(ModelProfileRecord.protocol == protocol.value)
    total = session.scalar(select(func.count()).select_from(ModelProfileRecord).where(*filters))
    statement = (
        select(ModelProfileRecord)
        .where(*filters)
        .order_by(ModelProfileRecord.created_at, ModelProfileRecord.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(session.scalars(statement).all()), total or 0


def request_fingerprint(payload: ModelProfileCreate) -> str:
    canonical = json.dumps(
        payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def existing_idempotent_profile(
    session: Session, idempotency_key: str, fingerprint: str
) -> ModelProfileRecord | None:
    record = session.scalar(
        select(ModelProfileRecord).where(ModelProfileRecord.idempotency_key == idempotency_key)
    )
    if record is not None and record.request_hash != fingerprint:
        raise AppError(
            409,
            "IDEMPOTENCY_CONFLICT",
            "The idempotency key was already used with a different request.",
        )
    return record


def create_model_profile(
    session: Session, payload: ModelProfileCreate, idempotency_key: str | None = None
) -> tuple[ModelProfileRecord, bool]:
    fingerprint = request_fingerprint(payload) if idempotency_key else None
    if idempotency_key and fingerprint:
        existing = existing_idempotent_profile(session, idempotency_key, fingerprint)
        if existing:
            return existing, False
    endpoint = endpoint_for(payload.model_type, payload.protocol)
    data = payload.model_dump(mode="json")
    connection = data.pop("connection")
    data["metadata_json"] = data.pop("metadata")
    record = ModelProfileRecord(
        **data,
        **connection,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        request_hash=fingerprint,
    )
    session.add(record)
    session.flush()
    from app.health.service import ensure_health_summary

    ensure_health_summary(session, record)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        if idempotency_key and fingerprint:
            existing = existing_idempotent_profile(session, idempotency_key, fingerprint)
            if existing:
                return existing, False
        raise
    session.refresh(record)
    return record, True


def update_model_profile(
    session: Session,
    profile_id: str,
    payload: ModelProfilePatch,
    expected_revision: int | None = None,
) -> ModelProfileRecord:
    record = get_model_profile_record(session, profile_id, for_update=True)
    check_revision(record, expected_revision)
    changes = payload.model_dump(mode="json", exclude_unset=True)
    model_type = payload.model_type or ModelType(record.model_type)
    protocol = payload.protocol or ModelProtocol(record.protocol)
    record.endpoint = endpoint_for(model_type, protocol)
    if "connection" in changes:
        current_connection = {
            "provider": record.provider,
            "base_url": record.base_url,
            "api_key": record.api_key,
            "auth_type": record.auth_type,
            "headers": record.headers,
            "timeout_seconds": record.timeout_seconds,
            "max_retries": record.max_retries,
        }
        merged = {**current_connection, **changes.pop("connection")}
        try:
            validated = ProfileConnection.model_validate(merged).model_dump(mode="json")
        except ValidationError as exc:
            raise AppError(422, "VALIDATION_ERROR", "Invalid connection configuration.") from exc
        changes.update(validated)
    if "metadata" in changes:
        changes["metadata_json"] = changes.pop("metadata")
    for field, value in changes.items():
        setattr(record, field, value)
    record.revision += 1
    record.updated_at = utc_now()
    from app.models.health import ModelProfileHealth

    health_summary = session.get(ModelProfileHealth, record.id)
    if health_summary is not None:
        from datetime import timedelta

        health_summary.next_check_at = record.updated_at.replace(tzinfo=None) + timedelta(seconds=2)
    session.commit()
    session.refresh(record)
    return record


def delete_model_profile(
    session: Session, profile_id: str, expected_revision: int | None = None
) -> None:
    record = get_model_profile_record(session, profile_id, for_update=True)
    check_revision(record, expected_revision)
    session.delete(record)
    session.commit()


def get_model_profile_runtime_config(session: Session, profile_id: str) -> ModelProfileRecord:
    record = get_model_profile_record(session, profile_id)
    if not record.enabled:
        raise AppError(404, "NOT_FOUND", "Distributable model profile not found.")
    return record
