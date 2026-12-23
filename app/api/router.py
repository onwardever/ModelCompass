from fastapi import APIRouter

from app.api import health, model_profiles, system
from app.api.model_profiles import get_model_profile_runtime_config

api_router = APIRouter()
api_router.include_router(system.router, prefix="/model-compass")
api_router.include_router(
    health.router,
    prefix="/model-compass/api/v1/model-profiles",
)
api_router.include_router(
    model_profiles.router,
    prefix="/model-compass/api/v1/model-profiles",
)
api_router.include_router(system.router, include_in_schema=False)
api_router.include_router(
    model_profiles.router,
    prefix="/api/v1/model-cards",
    include_in_schema=False,
)
legacy_config_router = APIRouter()
legacy_config_router.get("/config", include_in_schema=False, response_model=None)(
    get_model_profile_runtime_config
)
api_router.include_router(legacy_config_router, prefix="/api/v1/model-cards/{profile_id}")
