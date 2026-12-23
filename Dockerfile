FROM node:24-alpine AS frontend-build
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.5 AS uv
FROM python:3.13-slim AS backend-base
COPY --from=uv /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app
COPY --from=frontend-build /frontend/dist ./app/static
RUN uv sync --frozen --no-dev

FROM backend-base AS runtime
COPY alembic.ini ./
COPY alembic ./alembic
COPY docker/entrypoint.sh ./docker/entrypoint.sh
RUN chmod +x ./docker/entrypoint.sh && useradd --create-home --uid 10001 app
ENV MODELCOMPASS_HOST=0.0.0.0 \
    MODELCOMPASS_PORT=8000 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/model-compass/healthz', timeout=2)"
ENTRYPOINT ["/app/docker/entrypoint.sh"]

FROM backend-base AS backend-test
COPY alembic.ini ./
COPY alembic ./alembic
COPY tests ./tests
COPY docs/openapi.yaml ./docs/openapi.yaml
RUN uv sync --frozen
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
CMD ["sh", "-c", "ruff check app alembic tests && ruff format --check app alembic tests && mypy app && pytest"]
