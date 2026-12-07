#!/usr/bin/env bash
# Bash twin of scripts/lib/lpf_paths.py. Source it; it defines functions only.
# Compatible with macOS bash 3.2.

lpf_repo_root() {
  (cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
}

lpf_workspace() {
  if [ -n "${LPF_WORKSPACE:-}" ]; then
    printf '%s\n' "$LPF_WORKSPACE"
    return 0
  fi
  local root cwd
  root="$(lpf_repo_root)"
  cwd="$(pwd -P)"
  case "$cwd/" in
    "$root"/*)
      if [ -e "$root/.git" ]; then
        printf '%s\n' "$root/workspace"
      else
        printf '%s\n' "$HOME/landing-page-factory/workspace"
      fi
      ;;
    *)
      printf '%s\n' "$cwd/workspace"
      ;;
  esac
}

# lpf_env_value KEY -> prints the value from the environment or a .env file
# (cwd first, then the repo). Never sources the file.
lpf_env_value() {
  local key="$1" root file line value
  case "$key" in
    ''|*[!A-Za-z0-9_]*) return 1 ;;
  esac
  eval "value=\"\${$key:-}\""
  if [ -n "$value" ]; then
    printf '%s\n' "$value"
    return 0
  fi
  root="$(lpf_repo_root)"
  for file in "${LPF_ENV_FILE:-}" "$(pwd)/.env" "$root/.env"; do
    [ -n "$file" ] && [ -f "$file" ] || continue
    line="$(grep -E "^[[:space:]]*(export[[:space:]]+)?${key}[[:space:]]*=" "$file" | tail -n 1 || true)"
    [ -n "$line" ] || continue
    value="${line#*=}"
    value="$(printf '%s' "$value" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'\$/\1/")"
    if [ -n "$value" ]; then
      printf '%s\n' "$value"
      return 0
    fi
  done
  return 1
}
