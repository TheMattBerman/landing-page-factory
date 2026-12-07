#!/usr/bin/env bash
# Install Landing Page Factory into an agent skills directory.
# Compatible with macOS bash 3.2.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_NAME="landing-page-factory"
TARGET_BASE="${HOME}/.claude/skills"
CODEX=0
DRY_RUN=0

usage() {
  cat <<USAGE
Usage: $0 [--target PATH] [--codex] [--dry-run] [--help]

Install ${SKILL_NAME} into a local agent skills directory.
Works with any agent that reads SKILL.md skills (Claude Code, Cowork, Codex, ...).

Options:
  --target PATH   Base directory where the skill folder is installed (default: ${TARGET_BASE})
  --codex         Also install into \${CODEX_HOME:-~/.codex}/skills
  --dry-run       Show actions without copying files
  --help          Show this help

Nothing is created in the current directory. Your pages live in a workspace
outside the install (\$LPF_WORKSPACE, or ./workspace where you run the agent),
so reinstalling never touches them.
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      if [[ $# -lt 2 ]]; then
        echo "--target needs a path" >&2
        exit 1
      fi
      TARGET_BASE="$2"
      shift 2
      ;;
    --codex)
      CODEX=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      echo "Unknown arg: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 (3.10+) is required." >&2
  exit 1
fi

TARGETS=("${TARGET_BASE%/}")
if [[ "$CODEX" -eq 1 ]]; then
  TARGETS+=("${CODEX_HOME:-${HOME}/.codex}/skills")
fi

for BASE in "${TARGETS[@]}"; do
  TARGET_DIR="${BASE}/${SKILL_NAME}"
  if [[ "$TARGET_DIR" == "$SCRIPT_DIR" ]]; then
    echo "Refusing to install over the source checkout: ${TARGET_DIR}" >&2
    exit 1
  fi
  echo "Installing to: ${TARGET_DIR}"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[dry-run] mkdir -p '${BASE}'"
    echo "[dry-run] rsync -a --delete (excluding .git/ workspace/ memory/ __pycache__/ .env) '${SCRIPT_DIR}/' '${TARGET_DIR}/'"
    continue
  fi

  mkdir -p "$BASE"
  if command -v rsync >/dev/null 2>&1; then
    rsync -a --delete \
      --exclude '.git/' \
      --exclude '.github/' \
      --exclude 'workspace/' \
      --exclude 'memory/' \
      --exclude '__pycache__/' \
      --exclude 'evals/.tmp/' \
      --include '.env.example' \
      --exclude '.env' \
      --exclude '.env.*' \
      "$SCRIPT_DIR/" "$TARGET_DIR/"
  else
    rm -rf "$TARGET_DIR"
    mkdir -p "$TARGET_DIR"
    (cd "$SCRIPT_DIR" && tar -cf - \
      --exclude './.git' --exclude './.github' --exclude './workspace' --exclude './memory' \
      --exclude '__pycache__' --exclude './evals/.tmp' --exclude './.env' --exclude './.env.local' \
      .) | (cd "$TARGET_DIR" && tar -xf -)
  fi
  echo "Install complete: ${TARGET_DIR}"
done

if [[ "$DRY_RUN" -eq 0 ]]; then
  echo ""
  echo "Next: run ${TARGETS[0]}/${SKILL_NAME}/doctor.sh, then ask your agent:"
  echo "  Build me a landing page for https://yoursite.com"
fi
