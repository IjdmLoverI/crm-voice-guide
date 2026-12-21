#!/bin/sh
# The whole path without outside services: page, LiveKit, agent, Chromium, EspoCRM.
#   dev/e2e.sh             all scripts
#   dev/e2e.sh guard       one of: e2e (a whole visit), guard (abuse), crowd (three at once)
cd "$(dirname "$0")/.."
run() { docker compose -f dev/compose.yml -f dev/e2e.yml --progress quiet "$@"; }
mkdir -p probe/out
run up -d --force-recreate livekit agent web || exit 1
n=0; until run logs agent 2>&1 | grep -q "registered worker"; do
  n=$((n + 1)); [ "$n" -gt 60 ] && echo "the agent did not start" && run logs --tail 20 agent && exit 1; sleep 2
done
code=0
for script in ${*:-e2e guard crowd}; do
  echo "== $script"
  run --profile visitor run --rm --no-deps visitor \
    sh -c "cp /tests/$script.mjs /web-tests/ && cd /web-tests && node $script.mjs" || code=1
  echo "agent memory at its highest: $(run exec -T agent sh -c 'echo $(($(cat /sys/fs/cgroup/memory.peak) / 1048576))') MB"
done
run logs agent 2>&1 | grep -E '"level": "(ERROR|CRITICAL)"|full capacity' | cut -c1-400
run stop -t 5 livekit agent web
exit $code
