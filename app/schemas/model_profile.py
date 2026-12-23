from enum import StrEnum
from typing import Any, Self
from urllib.parse import urlsplit, urlunsplit

from pydantic import Field, field_validator, model_validator

from app.domain.protocols import ModelProtocol, ModelType
from app.models.entities import ModelProfileRecord
from app.schemas.common import InputSchema, OutputSchema, TimestampedSchema
from app.schemas.health_common import ProfileHealthBrief

RESOURCE_SUFFIXES = (
    "/chat/completions",
    "/responses",
    "/embeddings",
    "/rerank",
    "/audio/transcriptions",
    "/audio/speech",
)


class AuthType(StrEnum):
    BEARER = "bearer"
    NONE = "none"


def validate_base_url(value: str) -> str:
    value = value.strip().rstrip("/")
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("base_url must be a valid HTTP(S) URL") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("base_url must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password:
        raise ValueError("base_url must not contain user information")
    if parsed.query or parsed.fragment:
        raise ValueError("base_url must not contain query parameters or fragments")
    if any(parsed.path.endswith(suffix) for suffix in RESOURCE_SUFFIXES):
        raise ValueError("base_url must be an API root, not a resource URL")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


def validate_optional_base_url(value: str | None) -> str | None:
    return validate_base_url(value) if value is not None else None


class ProfileConnection(InputSchema):
    provider: str = Field(min_length=1, max_length=64)
    base_url: str = Field(max_length=1024)
    api_key: str = ""
    auth_type: AuthType = AuthType.BEARER
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=60, ge=1, le=600)
    max_retries: int = Field(default=2, ge=0, le=10)

    _validate_base_url = field_validator("base_url")(validate_base_url)

    @model_validator(mode="after")
    def validate_credentials(self) -> Self:
        if self.auth_type == AuthType.BEARER and not self.api_key.strip():
            raise ValueError("api_key is required when auth_type is bearer")
        return self


class ProfileConnectionPatch(InputSchema):
    provider: str | None = Field(default=None, min_length=1, max_length=64)
    base_url: str | None = Field(default=None, max_length=1024)
    api_key: str | None = None
    auth_type: AuthType | None = None
    headers: dict[str, str] | None = None
    timeout_seconds: int | None = Field(default=None, ge=1, le=600)
    max_retries: int | None = Field(default=None, ge=0, le=10)

    _validate_base_url = field_validator("base_url")(validate_optional_base_url)

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("At least one connection field is required")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Connection fields cannot be null")
        return self


class ModelProfileCreate(InputSchema):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    model: str = Field(min_length=1, max_length=255)
    model_type: ModelType
    protocol: ModelProtocol
    connection: ProfileConnection
    default_params: dict[str, Any] = Field(default_factory=dict)
    capabilities: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class ModelProfilePatch(InputSchema):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    model: str | None = Field(default=None, min_length=1, max_length=255)
    model_type: ModelType | None = None
    protocol: ModelProtocol | None = None
    connection: ProfileConnectionPatch | None = None
    default_params: dict[str, Any] | None = None
    capabilities: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    enabled: bool | None = None

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        if any(
            field != "description" and getattr(self, field) is None
            for field in self.model_fields_set
        ):
            raise ValueError("Only description can be null")
        return self


def profile_values(record: ModelProfileRecord) -> dict[str, Any]:
    return {
        "id": record.id,
        "name": record.name,
        "description": record.description,
        "model": record.model,
        "model_type": record.model_type,
        "protocol": record.protocol,
        "endpoint": record.endpoint,
        "connection": {
            "provider": record.provider,
            "base_url": record.base_url,
            "api_key": record.api_key,
            "auth_type": record.auth_type,
            "headers": record.headers,
            "timeout_seconds": record.timeout_seconds,
            "max_retries": record.max_retries,
        },
        "default_params": record.default_params,
        "capabilities": record.capabilities,
        "metadata": record.metadata_json,
        "revision": record.revision,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


class ModelProfileRuntimeConfig(TimestampedSchema):
    id: str
    name: str
    description: str | None
    model: str
    model_type: ModelType
    protocol: ModelProtocol
    endpoint: str
    connection: ProfileConnection
    default_params: dict[str, Any]
    capabilities: dict[str, Any]
    metadata: dict[str, Any]
    revision: int

    @classmethod
    def from_record(cls, record: ModelProfileRecord) -> Self:
        return cls(**profile_values(record))


class ModelProfileRead(ModelProfileRuntimeConfig):
    enabled: bool

    @classmethod
    def from_record(cls, record: ModelProfileRecord) -> Self:
        return cls(**profile_values(record), enabled=record.enabled)


class ModelProfileSummary(TimestampedSchema):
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

    @classmethod
    def from_record(cls, record: ModelProfileRecord, health: ProfileHealthBrief) -> Self:
        return cls(
            id=record.id,
            name=record.name,
            model=record.model,
            model_type=record.model_type,
            protocol=record.protocol,
            endpoint=record.endpoint,
            provider=record.provider,
            health=health,
            enabled=record.enabled,
            revision=record.revision,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )


class ModelProfileList(OutputSchema):
    items: list[ModelProfileSummary]
    total: int
    page: int
    page_size: int
