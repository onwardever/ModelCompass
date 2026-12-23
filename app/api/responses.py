from typing import Any

from app.schemas.common import ErrorResponse

NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse, "description": "Resource not found"}
}
VALIDATION: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponse, "description": "Validation failed"}
}
CONFLICT: dict[int | str, dict[str, Any]] = {
    409: {"model": ErrorResponse, "description": "Resource conflict"}
}
PRECONDITION: dict[int | str, dict[str, Any]] = {
    412: {"model": ErrorResponse, "description": "Revision precondition failed"}
}
