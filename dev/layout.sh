#!/bin/sh
# Checks the page at many window sizes and zoom levels. The page must already be running (see dev/cloud.yml).
cd "$(dirname "$0")/.." && ROOT=$(pwd -W 2>/dev/null || pwd)
MSYS_NO_PATHCONV=1 exec docker run --rm --init --memory 1g --network container:crm-voice-guide-dev-web-1 \
  -e SHOTS -v "$ROOT/tests:/tests:ro" -v "$ROOT/probe:/web-tests" mcr.microsoft.com/playwright:v1.60.0-noble \
  sh -c 'cp /tests/layout.mjs /web-tests/ && cd /web-tests && node layout.mjs'
