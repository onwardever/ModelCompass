import pytest
from pydantic import ValidationError

from app.schemas.model_profile import (
    ModelProfilePatch,
    ProfileConnection,
    ProfileConnectionPatch,
    validate_base_url,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://api.example.com/v1/", "https://api.example.com/v1"),
        ("http://127.0.0.1:8000", "http://127.0.0.1:8000"),
    ],
)
def test_base_url_normalization(value: str, expected: str) -> None:
    assert validate_base_url(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "api.example.com/v1",
        "ftp://api.example.com/v1",
        "https://user:secret@api.example.com/v1",
        "https://api.example.com/v1?version=1",
        "https://api.example.com/v1/chat/completions",
        "https://api.example.com:bad/v1",
    ],
)
def test_invalid_base_url(value: str) -> None:
    with pytest.raises(ValueError):
        validate_base_url(value)


def test_bearer_requires_api_key() -> None:
    with pytest.raises(ValidationError):
        ProfileConnection(provider="example", base_url="https://example.com/v1")


def test_empty_patch_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ModelProfilePatch()


@pytest.mark.parametrize(
    "field",
    [
        "name",
        "model",
        "model_type",
        "protocol",
        "connection",
        "default_params",
        "capabilities",
        "metadata",
        "enabled",
    ],
)
def test_patch_rejects_explicit_null(field: str) -> None:
    with pytest.raises(ValidationError):
        ModelProfilePatch.model_validate({field: None})


def test_patch_allows_clearing_description() -> None:
    assert ModelProfilePatch.model_validate({"description": None}).model_fields_set == {
        "description"
    }


@pytest.mark.parametrize(
    "field",
    ["provider", "base_url", "api_key", "auth_type", "headers", "timeout_seconds", "max_retries"],
)
def test_connection_patch_rejects_explicit_null(field: str) -> None:
    with pytest.raises(ValidationError):
        ProfileConnectionPatch.model_validate({field: None})
