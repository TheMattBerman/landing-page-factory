---
name: landing-page-factory
description: "Turn a URL or a dated brief into a proof-guarded landing page package: source extract and proof corpus, strategy, brand profile, copy, visuals, a single-file index.html and a QA verdict. Every number, quote and proof item on the page must trace to the source. Use when the user asks to build a landing page, make page variants per ad angle or audience, rerun a stage, check whether a page can ship, or match a page to a StealAds ad."
---

# Landing Page Factory

This is the orchestrator. It routes work to the stage skills, enforces their order and hard stops, and never does a stage's job itself.

The promise is **a landing page that doesn't invent proof**. A deterministic proof guard (`scripts/proof-guard.py`) checks every built page against the source corpus. The builder can never mark a page shippable. Only the `page-qa` stage can, and only when the proof guard passed.

## Stage skills

Read the stage skill before running its stage. Paths are relative to this file.

| Stage | Skill | Writes |
|---|---|---|
| 1. Extract | `skills/site-extract/SKILL.md` | `workspace/brands/<slug>/extract.json`, `extract.md`, `palette.json`, `corpus/` |
| 2. Strategy | `skills/page-strategy/SKILL.md` | `workspace/pages/<page>/strategy.json` + `strategy.md` |
| 3. Brand profile | `skills/brand-profile/SKILL.md` | `workspace/brands/<slug>/profile.md` (+ palette edits) |
| 4. Copy | `skills/page-copy/SKILL.md` | `workspace/pages/<page>/copy.md` |
| 5. Visuals | `skills/page-visuals/SKILL.md` | `workspace/pages/<page>/visuals/` + `manifest.json` |
| 6. Build | `skills/page-build/SKILL.md` | `index.html`, `meta.json`, `proof-guard.json`, `qa-auto.json`, `qa.md` scaffold |
| 7. QA | `skills/page-qa/SKILL.md` | final `qa.md` verdict |
| Out | `skills/stealads-handoff/SKILL.md` | StealAds brand assets + campaign preview (approval-gated) |
| In | `skills/stealads-angle-intake/SKILL.md` | `workspace/pages/<page>/inputs/stealads-*.json` (rival angles or your ad, for message match) |

`workspace/` is resolved by `scripts/lib/lpf_paths.py`: `$LPF_WORKSPACE`, else `./workspace` in the directory you run from, else the repo's own `workspace/` in a dev clone. It never lives inside an installed skill folder.

## Request modes

Classify every request first.

1. **Full pipeline** ("build me a landing page for https://…"): stages 1 → 7 in order.
2. **Variant** ("a version for enterprise buyers", "one page per ad angle"): reuse the brand's extract and profile. New page package per variant, then strategy → copy → visuals → build → QA.
3. **Stage rerun** ("rebuild visuals", "run QA again"): rerun the minimum downstream set.
   - strategy changed → copy, visuals, build, QA
   - brand profile or palette changed → copy, visuals, build, QA
   - copy or visuals changed → build, QA
   - source extract changed → the profile is stale; rerun brand-profile first
4. **Admin** ("what's missing?", "compare my variants"): inspect and report. Never fabricate missing artifacts.
5. **StealAds**: "send this page to StealAds" → `skills/stealads-handoff/SKILL.md`. "What angles are rivals winning with?" or "build the page for this StealAds ad" → `skills/stealads-angle-intake/SKILL.md`, then page-strategy.

## Scripted runner

`scripts/run-pipeline.py` runs the scripted parts (extract, build, proof guard) and pauses with exact instructions at each authored stage.

```bash
python3 scripts/run-pipeline.py --url https://example.com --page-name example-launch --format markdown
# after strategy / profile / copy / visuals exist:
python3 scripts/run-pipeline.py --page-name example-launch --format markdown
```

Exit codes: `0` requested stage finished, `2` paused for an authored stage, `3` QA verdict is blocked (proof guard failed or a hard fail), `1` error.

Admin helper: `python3 scripts/page-admin.py status --page-name <page>`, `suggest-name`, `compare-variants --prefix <brand> --format markdown`, `log-memory`.

## Hard stops

Never continue past these:

- no `strategy.json` for copy, visuals or build
- no unique mechanism identified
- no CTA destination (the builder hard-fails "CTA missing"; it never invents a CTA)
- proof too thin for the proposed claims
- Firecrawl expected but not configured: pause and ask before using the basic extractor (`--allow-basic-extract`)
- an image provider expected but not configured: ask whether to configure it, switch provider, or use operator assets

When blocked, say what is missing, which stage runs next, and what can be downgraded.

## Proof rules (non-negotiable)

- Every proof item in `strategy.json` carries `provenance` and a `source_ref` into the brand's corpus.
- `verified_source` means the exact text is in the scraped corpus. A manual brief can't produce `verified_source`; its facts are `operator_supplied` and ship only with `operator_attested: true`, `attested_by` and `attested_at`.
- `rival_ad_evidence` (from StealAds) is never proof. It may shape the angle, never the page's claims.
- The proof guard blocks any number, quote or proof item on the page that it can't find in the corpus.
- Unresolved review flags go to `qa.md` and `meta.json`, never onto the page. A flag clears only when a person sets `resolved: true` and `resolved_by`.

## Naming

Page packages live in `workspace/pages/<page>/`. Use `[brand]-[angle]` or `[brand]-[audience]-[angle]`, for example `acme-founders-speed`. Avoid `test`, `v2`, `new-one`. Brands live in `workspace/brands/<slug>/` (slug from the source hostname).

## Reporting

Always report: the mode, page package name(s), stages run or next, the proof-guard status, the QA verdict, and blockers or unresolved flags. For variants, give a flat table from `page-admin.py compare-variants`.

After a meaningful run, append a short note with `page-admin.py log-memory` (written to `memory/YYYY-MM-DD.md` beside the workspace).
