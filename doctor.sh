#!/usr/bin/env bash
# Landing Page Factory doctor. Read-only; exits 0 unless something is broken.
# Missing API keys are warnings: you can build pages without any of them.
# Compatible with macOS bash 3.2.
set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
. "$SCRIPT_DIR/scripts/lib/paths.sh"

FAILS=0
WARNS=0
ok()   { printf '  ok    %s\n' "$1"; }
warn() { printf '  warn  %s\n' "$1"; WARNS=$((WARNS + 1)); }
fail() { printf '  FAIL  %s\n' "$1"; FAILS=$((FAILS + 1)); }

echo "Landing Page Factory doctor ($(cat "$SCRIPT_DIR/VERSION" 2>/dev/null || echo unknown))"
echo "Install: $SCRIPT_DIR"

echo
echo "Runtime"
if command -v python3 >/dev/null 2>&1; then
  if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    ok "python3 $(python3 -c 'import platform; print(platform.python_version())')"
  else
    fail "python3 3.10+ required (found $(python3 -c 'import platform; print(platform.python_version())'))"
  fi
else
  fail "python3 not found"
fi
if python3 -c 'import PIL' >/dev/null 2>&1; then
  ok "Pillow available (StealAds uploads can be shrunk to 512 KiB)"
else
  warn "Pillow not installed (optional; only for shrinking large StealAds uploads)"
fi

echo
echo "Files"
for f in SKILL.md AGENTS.md .env.example \
         skills/landing-page-factory-orchestrator/scripts/run-pipeline.py \
         skills/site-extract/scripts/firecrawl_extract.py \
         skills/site-extract/scripts/basic_extract.py \
         skills/page-visuals/scripts/image_provider.py \
         skills/page-build/scripts/build-page.py \
         scripts/proof-guard.py scripts/stealads-handoff.py; do
  if [ -f "$SCRIPT_DIR/$f" ]; then ok "$f"; else fail "$f missing"; fi
done
if command -v python3 >/dev/null 2>&1; then
  if (cd "$SCRIPT_DIR" && find scripts skills -name '*.py' -print0 | xargs -0 python3 -c '
import sys, ast
for p in sys.argv[1:]:
    ast.parse(open(p, encoding="utf-8").read(), p)
') >/dev/null 2>&1; then
    ok "all Python scripts parse"
  else
    fail "a Python script does not parse (run: python3 -m py_compile <file>)"
  fi
fi

echo
echo "Workspace"
WS="$(lpf_workspace)"
if [ -d "$WS" ]; then
  ok "workspace: $WS"
else
  warn "workspace not created yet: $WS (it is created on first run; set LPF_WORKSPACE to choose)"
fi
if [ -d "$WS/brand" ]; then
  warn "legacy $WS/brand/ found; brands now live in $WS/brands/<slug>/"
fi

echo
echo "Keys (each one can spend money on that account)"
key_set() { lpf_env_value "$1" >/dev/null 2>&1; }
if key_set FIRECRAWL_API_KEY; then ok "FIRECRAWL_API_KEY set: live extraction spends Firecrawl credits"; else warn "FIRECRAWL_API_KEY not set: extraction pauses unless --allow-basic-extract"; fi
IMAGE_KEYS=0
for k in OPENAI_API_KEY GEMINI_API_KEY GOOGLE_AI_API_KEY BLOOM_API_KEY; do
  if key_set "$k"; then ok "$k set: image generation spends money"; IMAGE_KEYS=$((IMAGE_KEYS + 1)); fi
done
if [ "$IMAGE_KEYS" -eq 0 ]; then
  warn "no image provider key set: use operator assets or --dry-run placeholders"
fi

echo
echo "Images"
PROVIDER="$(lpf_env_value IMAGE_PROVIDER 2>/dev/null || echo openai)"
FALLBACK="$(lpf_env_value IMAGE_FALLBACK_PROVIDER 2>/dev/null || echo gemini)"
TIER="$(lpf_env_value IMAGE_TIER 2>/dev/null || echo standard)"
case "$PROVIDER" in nano-banana) PROVIDER="gemini (nano-banana is a deprecated alias)" ;; esac
echo "  provider: $PROVIDER, fallback: $FALLBACK (runs only when its key is set), tier: $TIER"
case "$TIER" in
  standard) echo "  models: openai gpt-image-2.6-flare, gemini gemini-3.1-flash-image" ;;
  premium)  echo "  models: openai gpt-image-2.6-sunburst, gemini gemini-3-pro-image (costs more per image)" ;;
  *) fail "IMAGE_TIER must be standard or premium (got $TIER)" ;;
esac

echo
if [ "$FAILS" -gt 0 ]; then
  echo "doctor: $FAILS failure(s), $WARNS warning(s)"
  exit 1
fi
echo "doctor: ok ($WARNS warning(s))"
exit 0
