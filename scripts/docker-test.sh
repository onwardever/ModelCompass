#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
cleanup() {
  docker compose --profile test --profile e2e down --remove-orphans
}
trap cleanup EXIT

docker compose --profile test run --build --rm backend-test
docker compose --profile test run --build --rm frontend-test
docker compose --profile e2e up --build --abort-on-container-exit --exit-code-from e2e e2e
