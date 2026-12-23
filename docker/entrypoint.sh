#!/bin/sh
set -eu

alembic upgrade head
exec uvicorn app.main:app --host "${MODELCOMPASS_HOST}" --port "${MODELCOMPASS_PORT}"
