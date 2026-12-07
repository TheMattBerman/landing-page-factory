#!/usr/bin/env bash
# Thin wrapper kept for compatibility: the extractor is basic_extract.py (stdlib Python).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$SCRIPT_DIR/basic_extract.py" "$@"
