#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../frontend"
npm run check
npm run test:run
npm run build
