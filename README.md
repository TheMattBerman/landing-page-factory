# Landing Page Factory

An AI agent skill kit that turns a URL into a landing page with the brand's real voice, real proof, and no AI slop. Every number, quote and proof item on the page has to trace back to the source site, or the page doesn't ship.

Works with any agent that reads `SKILL.md` skills: Claude Code, Claude Cowork, Codex, and others.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

---

**Extract → Strategize → Profile → Write → Visuals → Build → Proof guard → QA**

- **Site Extract**: pull claims, proof, CTAs, mechanism language and visual identity from a URL, and save the source text as a proof corpus
- **Page Strategy**: map the mechanism, control claims, tag every proof item with provenance, route by page type
- **Brand Profile**: an evidence-backed voice and visual system
- **Page Copy**: conversion copy with claim control and a mandatory reduction pass
- **Page Visuals**: images by preservation class (exact product, branded environment, concept support)
- **Page Build**: a responsive single-file HTML page, then the proof guard
- **Page QA**: the final gate; only this stage can call a page shippable

The result is a page package: strategy, copy, visuals, `index.html`, `meta.json`, a proof-guard report and a QA report.

---

## Why This Exists

I've spent 20 years in marketing. Scaled Fireball Whisky from one state to a billion-dollar global brand. Ran campaigns for Heineken, Hennessy, Buffalo Trace. Now I run [Emerald Digital](https://emerald.digital), an AI-first marketing agency.

Here's what I learned: The bottleneck in paid media isn't the ads. It's the landing pages.

You can spin up 50 ad variants in Meta in an hour. Different angles, different segments, different hooks. But they all point to the same landing page. The ad says "save 3 hours a week" and the landing page says "the most powerful platform for teams." Disconnect. The click dies.

Every marketer knows the ad-to-page experience should be seamless. Nobody does it because building a unique landing page per ad angle is physically impossible at human speed.

```
Products × Segments × Angles × Geos = Hundreds of pages nobody has time to build
```

This kit makes that possible. Not with generic AI slop, but with a controlled pipeline that preserves your brand's actual mechanism, proof, and trust cues.

---

## Install

```bash
git clone https://github.com/TheMattBerman/landing-page-factory.git
cd landing-page-factory
./install.sh            # copies the kit to ~/.claude/skills/landing-page-factory
./install.sh --codex    # also to ${CODEX_HOME:-~/.codex}/skills
./install.sh --dry-run --codex   # show what would happen
./doctor.sh             # check python, keys, provider and tier
```

`install.sh` copies the kit (skills, scripts, schemas, references) into the agent's skills folder. It creates nothing in the current directory. Your pages live in a **workspace outside the install**: `$LPF_WORKSPACE` if set, else `./workspace` where you run the agent (inside a git checkout of this repo, its own `workspace/`). Reinstalling never touches it. `./uninstall.sh` removes the installed copy.

Requirements: Python 3.10+ (stdlib only; Pillow is optional, for shrinking StealAds uploads). No `jq` or `rg` needed.

**Claude Cowork:** upload the whole repo, or at least the `skills/` tree. References are bundled per skill (`skills/page-build/references/`, `skills/page-qa/references/`); there is no top-level references folder.

Copy `.env.example` to `.env` and set only what you use. Every `*_API_KEY` there enables a paid API.

---

## Quick start

Talk to your agent:

> Build a landing page for https://example.com aimed at first-time buyers.

The agent follows the root `SKILL.md`: it runs the scripted stages, pauses at each stage it has to author, and tells you what it needs.

Or drive the runner yourself:

```bash
python3 scripts/run-pipeline.py --url https://example.com --page-name example-launch --through page-qa
```

Exit codes: `0` the requested stage finished, `2` paused (an authored stage or a missing key needs attention), `3` blocked (the proof guard failed or a hard fail), `1` error. `python3 scripts/page-admin.py status --page-name example-launch` shows where a page stands.

Without `FIRECRAWL_API_KEY` the runner pauses at extraction. Pass `--allow-basic-extract` to accept the low-confidence stdlib extractor instead.

---

## The pipeline

| Stage | Skill | Writes |
|---|---|---|
| Extract | `skills/site-extract/SKILL.md` | `brands/<slug>/extract.json`, `extract.md`, `palette.json`, `corpus/` |
| Strategy | `skills/page-strategy/SKILL.md` | `pages/<page>/strategy.json`, `strategy.md` |
| Profile | `skills/brand-profile/SKILL.md` | `brands/<slug>/profile.md` (stamped with the extract id) |
| Copy | `skills/page-copy/SKILL.md` | `pages/<page>/copy.md` |
| Visuals | `skills/page-visuals/SKILL.md` | `pages/<page>/visuals/` + `manifest.json` |
| Build | `skills/page-build/SKILL.md` | `index.html`, `meta.json`, `proof-guard.json`, `qa-auto.json`, `qa.md` |
| QA | `skills/page-qa/SKILL.md` | the final `qa.md` verdict |

Paths are relative to the workspace. Brands are scoped per slug, so a second brand never reuses the first brand's profile.

---

## Proof guard

`scripts/proof-guard.py --page-dir <page>` runs after every build. It reads the built page and the brand's corpus (the source text saved at extraction) and fails the page when:

- a number (digits, `$`, `%`, `+`, or spelled out like "two million") isn't in a rendered proof item or allowed claim **and** in the corpus
- a testimonial or quoted passage isn't in the corpus, or its attribution isn't next to it
- a proof item claims `verified_source` but its snippet isn't in a scraped page (a manual brief can't verify anything)
- placeholder, missing, rival-ad or unattested operator proof leaks onto the page
- a forbidden claim, an internal string or a mislabeled illustration appears

A failed guard makes the verdict `blocked`. The builder only ever writes `needs-review` or `blocked`; `shippable` is set by the page-qa stage, and only when the guard passed, every dimension passed and every review flag is resolved.

Provenance classes:

| Provenance | Meaning | Can ship? |
|---|---|---|
| `verified_source` | Snippet found in a scraped page of the corpus | Yes |
| `derived_source` | Inferred from cited items; never numeric | Yes, without numbers |
| `operator_supplied` | From the operator, with `operator_attested`, `attested_by`, `attested_at` | Yes, when attested |
| `placeholder_draft`, `missing` | Gaps | No |
| `rival_ad_evidence` | Competitor ads (StealAds intake) | Never |

Real testimonials that aren't on the scraped pages go in `brand/testimonials.json` with the quote, attribution, an https source URL and the capture date; the guard adds them to the corpus.

---

## Models and providers

`skills/page-visuals/scripts/image_provider.py` generates one shot and records it in `visuals/manifest.json` (provider, model, tier, quality, sha256).

| Provider | Standard tier (default) | Premium tier | Key |
|---|---|---|---|
| `openai` (default) | `gpt-image-2.6-flare` | `gpt-image-2.6-sunburst` | `OPENAI_API_KEY` |
| `gemini` | `gemini-3.1-flash-image` | `gemini-3-pro-image` | `GEMINI_API_KEY` (or `GOOGLE_AI_API_KEY`) |
| `bloom` (opt-in) | Bloom standard | none | `BLOOM_API_KEY` |
| `command` | your adapter | | `IMAGE_PROVIDER_COMMAND` |
| `mock` | deterministic PNG, no spend | | none |

- `IMAGE_PROVIDER` (default `openai`), `IMAGE_FALLBACK_PROVIDER` (default `gemini`), `IMAGE_TIER` (`standard` or `premium`). `--model` overrides the tier.
- The fallback runs only if the primary fails **and** the fallback's key is set. No silent call to a second paid vendor.
- `exact_product` shots need a real reference image (`--ref`), or the helper exits 2.
- `--dry-run` uses the mock provider.
- The Gemini adapter uses the documented Interactions API; its response parsing is defensive and should be checked on first live use.

**Bloom** is optional (`IMAGE_PROVIDER=bloom`). It onboards the brand from the source URL and generates on-brand images. Referral link: [try Bloom](https://go.trybloom.ai/matthew-berman) (first 100 users get 15 free credits; this is a referral link).

Operator assets are always valid: drop them in `visuals/` and add a manifest entry with `status: operator_supplied`. No image key is required to build a page.

### Extraction

Firecrawl v2 (`FIRECRAWL_API_KEY`) gives the best extraction: branding, markdown, links and a screenshot in one scrape (about 1 credit). `--deep` adds one map call plus up to `--max-pages` scrapes and prints the credit estimate first. Without a key, the stdlib basic extractor works on a URL or a saved HTML file, at low confidence.

---

## StealAds

StealAds finds the angles that are winning; Landing Page Factory builds the matched, proof-guarded page; StealAds then makes ads that only say what the page can prove.

**StealAds (winning angles) → Landing Page Factory (matched page, proof-guarded) → StealAds (campaign with the page's verified proof)**

- **In:** `skills/stealads-angle-intake/SKILL.md` writes `inputs/stealads-angles.json` (rival angles) or `inputs/stealads-ad.json` (one ad to match). Strategy may use them to pick the angle and hero framing; rival claims never reach the page. `scripts/validate-stealads-intake.py` checks the files.
- **Out:** `scripts/stealads-handoff.py --page-dir <page>` (local, no spend) packages a shippable page: verified proof points, real product and lifestyle images (never illustrations), and a prompt draft. `offer` is always null; prices are only ever asked about. `skills/stealads-handoff/SKILL.md` walks the agent through brand pick, asset upload and a campaign **preview** that needs your explicit yes before anything is spent.

Both need the StealAds connector in your agent.

---

## Evals

```bash
LPF_OFFLINE=1 python3 evals/run.py
```

Offline, no keys: mocked Firecrawl, OpenAI, Gemini and Bloom on localhost; any other network attempt fails the run. Covers extraction, the image providers, the builder's accessibility checks, proof-guard positives and negatives, verdict rules, brand scoping, deterministic examples, the StealAds gates, the secret guard, install and docs lint. CI runs the same suite on Ubuntu and macOS (`.github/workflows/evals.yml`).

`./scripts/check-secrets.sh` blocks commits that contain real-looking keys. `python3 scripts/build-examples.py --check` proves the examples rebuild byte for byte.

---

## Examples

- `examples/ridge-wallet-preview/`: built from a dated public capture of ridge.com; only claims that capture supports. Not affiliated with Ridge.
- `examples/stealads-preview/`: a demo built from a dated brief and a dated capture of stealads.ai; testimonials quoted as published there, with source URL and capture date. No prices or results.

See `examples/README.md`.

---

## Project structure

```
SKILL.md                     orchestrator: stage order, hard stops, exit codes
AGENTS.md / CLAUDE.md        agent instructions
install.sh, uninstall.sh, doctor.sh
.env.example                 every key and what it spends
skills/
  landing-page-factory-orchestrator/   run-pipeline.py, page-admin.py
  site-extract/              firecrawl_extract.py, basic_extract.py
  page-strategy/  brand-profile/  page-copy/
  page-visuals/              image_provider.py + providers/ (openai, gemini, bloom, command, mock)
  page-build/                build-page.py, references/ (anti-slop, font allowlist)
  page-qa/                   references/eval-rubric.md
  stealads-handoff/  stealads-angle-intake/
scripts/                     proof-guard.py, stealads-handoff.py, build-examples.py,
                             check-secrets.sh, record-firecrawl-fixture.py, lib/
schemas/                     strategy, meta, visual manifest, proof guard
evals/                       run.py + fixtures
examples/                    ridge-wallet-preview, stealads-preview
```

---

## Non-negotiables

1. **Preserve mechanism before improving aesthetics.** A pretty page that weakens the mechanism is a bad page.
2. **Preserve proof integrity.** Never invent testimonials, stats, logos, awards, or guarantees. The proof guard enforces it.
3. **Stop or downgrade when source signal is weak.** Don't fake confidence.
4. **Preserve trust-critical category conventions.** Don't redesign trust away.
5. **Every downstream stage reads from explicit artifacts, not vibes.**

Anti-slop rules live in `skills/page-build/references/anti-slop.md`. They apply after brand fidelity: if one conflicts with a legitimate trust convention, the trust convention wins.

---

## Cost

| Piece | Cost |
|---|---|
| The skills | Free (MIT) |
| Firecrawl | About 1 credit per page scraped; free tier available |
| Images | Per image, by provider and tier; premium costs more |
| StealAds | Credits per ad, always previewed before you approve |
| Evals, builds, proof guard, handoff packaging | Free, offline |

---

## Contributing

PRs welcome. Ideas: deployment integrations (Vercel, Netlify, Cloudflare Pages), more page templates, CMS export, multi-language copy. Run `python3 evals/run.py` before opening a PR.

---

MIT License. Built by [Matt Berman](https://twitter.com/themattberman): [Big Players](https://bigplayers.co) newsletter, [Emerald Digital](https://emerald.digital).

Stop building one landing page and hoping it works for everyone. Build the page that matches every ad, every segment, every angle.
