#!/usr/bin/env bash
# Thin wrapper; see image_provider.py --help.
set -eu
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$SCRIPT_DIR/image_provider.py" "$@"
