#!/bin/sh
# One spoken conversation through LiveKit Cloud, with an interruption. See tests/voice.mjs.
cd "$(dirname "$0")/.."
docker exec crm-voice-guide-dev-db-1 mariadb -uroot -pdevroot espocrm -e \
  "update contact set deleted=1 where last_name like 'Stone%'"
exec docker compose -f dev/compose.yml -f dev/cloud.yml --profile visitor run --rm --no-deps \
  -e INTERRUPT_AFTER visitor sh -c 'cp /tests/voice.mjs /web-tests/ && cd /web-tests && node voice.mjs'
