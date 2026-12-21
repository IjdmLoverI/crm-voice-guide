#!/bin/sh
# Talks to the real Claude in text, against the local EspoCRM. Needs ANTHROPIC_API_KEY in .env.
cd "$(dirname "$0")/.." && ROOT=$(pwd -W 2>/dev/null || pwd)
MSYS_NO_PATHCONV=1 exec docker run --rm --init --memory 1500m --network crm-voice-guide-dev_default \
  --env-file .env -e PYTHONPATH=/app:/tests -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$ROOT/agent:/app:ro" -v "$ROOT/tests:/tests:ro" -w /tests \
  "${TEST_IMAGE:-crm-voice-guide-test}" python live_claude.py "$@"
