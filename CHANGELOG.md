# Changelog

## 2.0.0 (2026-12-07)

Breaking: install location, workspace paths, image provider defaults and output schemas all changed.

### Removed
- OpenClaw / clawdbot support: `clawdbot.json`, `IDENTITY.md`, `SOUL.md` (its boundaries moved into `AGENTS.md`), OpenClaw frontmatter in every skill, and the slash-command docs.
- The old helper scripts `select-build-images.py`, `prepare-build-meta.py`, `resolve-visual-assets.py`, `html-image-context.py`, `eval-summary.sh`, the shell Bloom and Nano Banana adapters, and `update_visual_manifest.py`.

### Install and workspace
- `install.sh` copies the kit into `~/.claude/skills/landing-page-factory` (`--codex` adds `~/.codex/skills`, `--target`, `--dry-run`) and creates nothing in the current directory. `uninstall.sh` added.
- Pages live in a workspace outside the install (`$LPF_WORKSPACE`, else `./workspace`). Brands are scoped per slug in `workspace/brands/<slug>/`; the shared `workspace/brand/` slot is read only as a legacy fallback.

### Proof guard and verdicts
- New `scripts/proof-guard.py`: every number, quote and proof item on a built page must trace to the brand's saved source corpus. A failure blocks the page.
- The builder writes only `needs-review` or `blocked`; `shippable` comes only from page-qa, and only with a passing guard, no failing dimension and no open review flag.
- `brand/testimonials.json` accepts real testimonials with a source URL and capture date.
- JSON schemas for strategy, meta, visual manifest and proof-guard output.

### Extraction
- Firecrawl v2 adapter and a basic extractor in stdlib Python. Both save the source text as `corpus/` and stamp an `extract_id`. Brand name comes from `brandName`. Errors leave no partial output. `--deep` maps once and prints the credit estimate.

### Images
- OpenAI GPT Image 2.6 is the default provider (`gpt-image-2.6-flare` standard, `gpt-image-2.6-sunburst` premium). Built-in Gemini adapter (`gemini-3.1-flash-image`, `gemini-3-pro-image`). Bloom is opt-in. Mock provider for tests.
- The fallback only runs when its key is set; non-JSON provider output and non-image bytes are failures; `exact_product` needs a reference image.

### Builder
- Section-driven template from `copy.md`, with no brand-specific or internal text; one h1, lang from locale, alt/width/height on every image, focus styles, AA contrast, illustrations captioned.

### StealAds
- `scripts/stealads-handoff.py` and `skills/stealads-handoff/` send a shippable page's verified proof and real images to StealAds, with a cost preview before any spend.
- `skills/stealads-angle-intake/` and `scripts/validate-stealads-intake.py` bring rival angles and ad hooks into strategy, never onto the page.

### Tooling
- Offline eval suite (`evals/run.py`) and CI on Ubuntu and macOS.
- `scripts/check-secrets.sh` rewritten in Python; it no longer passes silently without `rg`.
- `doctor.sh` rewritten: paths relative to the install, provider/tier report, warnings for missing keys.
- `scripts/build-examples.py` rebuilds the examples deterministically.

### Examples
- `ridge-wallet-preview` rebuilt from a dated ridge.com capture; unsupported numbers removed.
- `stealads-preview` rebuilt as a demo from a dated brief and a dated Firecrawl capture of stealads.ai; its testimonials are the ones published there, sourced in `brand/testimonials.json`. No prices.

## 1.0.0
- Initial release.
