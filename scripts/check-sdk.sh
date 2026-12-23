#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../sdk/python"
uv lock --check
uv run ruff format --check src tests
uv run ruff check src tests
uv run mypy src
uv run mypy tests
uv run pytest
