#!/bin/sh
# Runs the tests in Docker against the local EspoCRM. Usage: dev/test.sh [pytest arguments]
cd "$(dirname "$0")/.." && ROOT=$(pwd -W 2>/dev/null || pwd)
MSYS_NO_PATHCONV=1 exec docker run --rm --init --memory 1500m --network crm-voice-guide-dev_default \
  -v "$ROOT/agent:/app:ro" -v "$ROOT/tests:/tests:ro" -w /tests -e PYTHONDONTWRITEBYTECODE=1 \
  "${TEST_IMAGE:-crm-voice-guide-test}" pytest -q -p no:cacheprovider "$@"
