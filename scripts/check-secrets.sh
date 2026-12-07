#!/usr/bin/env bash
# Secret guard (no ripgrep needed). See check-secrets.py. Bash 3.2 compatible.
set -eu
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$SCRIPT_DIR/check-secrets.py" "$@"
