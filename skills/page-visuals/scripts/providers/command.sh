#!/usr/bin/env bash
# Generic "command" provider: runs your own adapter.
#   IMAGE_PROVIDER=command
#   IMAGE_PROVIDER_COMMAND="/path/to/adapter --flag"   (NANO_BANANA_COMMAND is read as a legacy alias)
# The adapter receives the job JSON path as its last argument and must print one
# JSON result object on stdout (see providers/_common.py). Its stderr is kept
# separate so warnings never corrupt the JSON (B11). Bash 3.2 compatible.
set -eu

ACTION="${1:-}"
JOB_FILE="${2:-}"
if [ "$ACTION" != "generate" ] || [ -z "$JOB_FILE" ]; then
  echo '{"provider":"command","status":"failed","reason":"usage: command.sh generate JOB.json"}'
  exit 1
fi
CMD="${IMAGE_PROVIDER_COMMAND:-${NANO_BANANA_COMMAND:-}}"
if [ -z "$CMD" ]; then
  echo '{"provider":"command","status":"failed","reason":"IMAGE_PROVIDER_COMMAND is not set"}'
  exit 10
fi
# The command string is split by the shell exactly once, as written by the operator;
# the job path is passed as a separate, quoted argument.
bash -c "$CMD \"\$1\"" lpf-command "$JOB_FILE"
