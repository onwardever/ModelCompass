import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.api.dependencies import DbSession
from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import get_engine
from app.core.errors import register_exception_handlers
from app.health.metrics import render_metrics
from app.health.scheduler import HealthScheduler

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        force=True,
    )
    get_engine()
    scheduler = HealthScheduler() if settings.health_monitor_enabled else None
    if scheduler is not None:
        scheduler.start()
    try:
        yield
    finally:
        if scheduler is not None:
            scheduler.stop()


app = FastAPI(
    title="ModelCompass API",
    version=__version__,
    description=(
        "API-first management and distribution of self-contained AI model profiles. "
        "Each profile contains model settings and its upstream connection. "
        "The service does not proxy model requests."
    ),
    lifespan=lifespan,
    docs_url="/model-compass/docs",
    openapi_url="/model-compass/openapi.json",
    redoc_url=None,
)
settings = get_settings()
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
app.include_router(api_router)
register_exception_handlers(app)


@app.middleware("http")
async def mark_legacy_api(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/model-cards"):
        response.headers["Deprecation"] = "true"
        response.headers["Link"] = '</model-compass/api/v1/model-profiles>; rel="successor-version"'
    return response


if (STATIC_DIR / "assets").is_dir():
    app.mount(
        "/model-compass/assets",
        StaticFiles(directory=STATIC_DIR / "assets"),
        name="assets",
    )


@app.get("/model-compass/metrics", include_in_schema=False)
def prometheus_metrics(db: DbSession) -> Response:
    return Response(
        render_metrics(db),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@app.get("/", include_in_schema=False)
def service_root() -> RedirectResponse:
    return RedirectResponse(url="/model-compass/", status_code=308)


@app.get("/model-cards", include_in_schema=False)
def legacy_console() -> RedirectResponse:
    return RedirectResponse(url="/model-compass/model-profiles", status_code=308)


@app.get("/model-compass/{full_path:path}", include_in_schema=False)
def serve_frontend(full_path: str) -> Response:
    if full_path.startswith(("api/", "docs", "openapi.json", "healthz", "metrics")):
        raise HTTPException(status_code=404, detail="Not Found")
    index_path = STATIC_DIR / "index.html"
    if not index_path.is_file():
        if full_path:
            raise HTTPException(status_code=404, detail="Not Found")
        return JSONResponse(
            {
                "name": "ModelCompass",
                "version": __version__,
                "docs": "/model-compass/docs",
            }
        )
    if full_path:
        requested = (STATIC_DIR / full_path).resolve()
        if requested.is_relative_to(STATIC_DIR) and requested.is_file():
            return FileResponse(requested)
    return FileResponse(index_path, headers={"Cache-Control": "no-cache"})
