#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
uv lock --check
uv run ruff check app alembic tests
uv run ruff format --check app alembic tests
uv run mypy app
uv run pytest
