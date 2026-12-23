from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import DbSession
from app.schemas.common import HealthResponse

router = APIRouter(tags=["system"])


@router.get(
    "/healthz",
    response_model=HealthResponse,
    operation_id="healthCheck",
    responses={503: {"model": HealthResponse, "description": "Database unavailable"}},
)
def health_check(db: DbSession) -> HealthResponse | JSONResponse:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "database": "down"},
        )
    return HealthResponse(status="ok", database="up")
