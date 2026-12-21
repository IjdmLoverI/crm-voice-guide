#!/bin/sh
# The LiveKit CLI in Docker. Its sign-in is kept in the volume "crm-voice-guide-lk".
cd "$(dirname "$0")/.." && ROOT=$(pwd -W 2>/dev/null || pwd)
MSYS_NO_PATHCONV=1 exec docker run --rm -e HOME=/cfg -v crm-voice-guide-lk:/cfg -v "$ROOT:/work" \
  -w "/work/${LK_DIR:-}" livekit/livekit-cli:latest "$@"
