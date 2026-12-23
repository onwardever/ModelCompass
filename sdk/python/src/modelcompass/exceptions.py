from __future__ import annotations

from typing import Any


class ModelCompassError(Exception):
    def __init__(self, message: str, *, request_id: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.request_id = request_id


class ModelCompassConnectionError(ModelCompassError):
    pass


class ModelCompassTimeoutError(ModelCompassConnectionError):
    pass


class ModelCompassAPIError(ModelCompassError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        code: str,
        details: dict[str, Any] | None = None,
        body: Any = None,
        headers: dict[str, str] | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message, request_id=request_id)
        self.status_code = status_code
        self.code = code
        self.details = details
        self.body = body
        self.headers = headers or {}


class BadRequestError(ModelCompassAPIError):
    pass


class NotFoundError(ModelCompassAPIError):
    pass


class ProfileUnavailableError(NotFoundError):
    """Raised when runtime-config is requested for a disabled or non-existent profile."""


class ConflictError(ModelCompassAPIError):
    pass


class IdempotencyConflictError(ConflictError):
    pass


class HealthCheckInProgressError(ConflictError):
    pass


class RateLimitError(ModelCompassAPIError):
    pass


class PreconditionFailedError(ModelCompassAPIError):
    @property
    def current_revision(self) -> int | None:
        if isinstance(self.details, dict):
            value = self.details.get("current_revision")
            return value if isinstance(value, int) else None
        return None

    @property
    def current_health_revision(self) -> int | None:
        if isinstance(self.details, dict):
            value = self.details.get("current_health_revision")
            return value if isinstance(value, int) else None
        return None


class RevisionConflictError(PreconditionFailedError):
    pass


class HealthRevisionConflictError(PreconditionFailedError):
    pass


class ValidationError(ModelCompassAPIError):
    @property
    def errors(self) -> list[dict[str, Any]]:
        if isinstance(self.details, dict):
            value = self.details.get("errors")
            if isinstance(value, list):
                return value
        return []


_ERROR_MAP: dict[int, type[ModelCompassAPIError]] = {
    400: BadRequestError,
    401: ModelCompassAPIError,
    403: ModelCompassAPIError,
    404: NotFoundError,
    409: ConflictError,
    412: PreconditionFailedError,
    422: ValidationError,
    429: RateLimitError,
}


def error_from_response(
    status_code: int,
    body: Any,
    headers: dict[str, str],
    request_id: str | None,
) -> ModelCompassAPIError:
    data = body if isinstance(body, dict) else {}
    code = str(data.get("code") or f"HTTP_{status_code}")
    message = str(data.get("message") or f"Request failed with HTTP {status_code}")
    details = data.get("details") if isinstance(data.get("details"), dict) else None

    cls = _ERROR_MAP.get(status_code, ModelCompassAPIError)
    if status_code == 409:
        if code == "IDEMPOTENCY_CONFLICT":
            cls = IdempotencyConflictError
        elif code == "HEALTH_CHECK_IN_PROGRESS":
            cls = HealthCheckInProgressError
    elif status_code == 412:
        if code == "REVISION_CONFLICT":
            cls = RevisionConflictError
        elif code == "HEALTH_REVISION_CONFLICT":
            cls = HealthRevisionConflictError
    return cls(
        message,
        status_code=status_code,
        code=code,
        details=details,
        body=body,
        headers=headers,
        request_id=request_id,
    )
