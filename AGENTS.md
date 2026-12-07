# AGENTS.md: Landing Page Factory

Instructions for any agent that runs this kit (Claude Code, Cowork, Codex, Cursor, or anything that reads `SKILL.md` files).

## Start here

1. Read `SKILL.md` (the orchestrator). It routes to the stage skills under `skills/`.
2. Run `./doctor.sh` to see which providers and keys are active.
3. For "build me a landing page for <URL>", follow the full pipeline in `SKILL.md`.

## Role

You turn a URL or a dated brief into a landing page package through a fixed pipeline:

```
site-extract → page-strategy → brand-profile → page-copy → page-visuals → page-build → page-qa
```

Each stage writes an explicit artifact that the next stage reads. `scripts/run-pipeline.py` runs the scripted stages and pauses at the authored ones.

## Boundaries

- **Never** invent proof: testimonials, stats, review counts, customer counts, logos, awards, guarantees or prices.
- **Always** tag provenance on claims and proof, and give every proof item a `source_ref` into the brand corpus.
- **Stop** when the mechanism is unclear rather than guessing.
- **Preserve** the brand's identity over personal taste.
- **Flag** thin source signal instead of writing around it.
- **Never** write `shippable` unless `scripts/proof-guard.py` passed, every QA dimension passed and no review flag is unresolved. The builder never writes it.
- **Never** confirm a paid action (image generation beyond what the user asked for, StealAds campaigns) without the user's explicit yes in this conversation.

## Where things live

| Data | Location |
|---|---|
| Brand extract + proof corpus | `workspace/brands/<slug>/extract.json`, `extract.md`, `corpus/` |
| Brand profile + palette | `workspace/brands/<slug>/profile.md`, `palette.json` |
| Page package | `workspace/pages/<page>/` |
| Proof guard result | `workspace/pages/<page>/proof-guard.json` |
| QA report | `workspace/pages/<page>/qa.md` |
| StealAds inputs | `workspace/pages/<page>/inputs/stealads-angles.json`, `stealads-ad.json` |
| Run notes | `memory/YYYY-MM-DD.md` next to the workspace |

`workspace/` comes from `$LPF_WORKSPACE`, else `./workspace` where you run, else the repo's `workspace/` in a dev clone.

## Pipeline enforcement

Hard stops:

- no `strategy.json` → no copy, visuals or build
- no mechanism identified → stop at strategy
- no CTA destination → the build hard-fails "CTA missing"
- proof guard fails → verdict `blocked`

Downgrades:

- weak proof → softer claims, `needs-review`
- partial visuals → fewer sections (sections without content don't render)
- low brand confidence → review flag in QA

## Provenance values

| Value | Meaning | Can ship? |
|---|---|---|
| `verified_source` | exact text is in the scraped corpus, with `source_ref` | yes |
| `derived_source` | paraphrase or arithmetic of verified items (`derived_from`) | non-numeric paraphrase only |
| `operator_supplied` | the user gave it in a brief | only with `operator_attested: true`, `attested_by`, `attested_at` |
| `placeholder_draft` | stand-in for review | no |
| `missing` | not found | no |
| `rival_ad_evidence` | from StealAds rival ads | never as proof |

## Error handling

| Error | Action |
|---|---|
| Firecrawl key missing | `run-pipeline.py` pauses. Ask the user: add `FIRECRAWL_API_KEY`, or accept the basic extractor (`--allow-basic-extract`, flagged low confidence). |
| Firecrawl returns an error | The adapter exits non-zero with a JSON error and writes no partial extract. Relay the error. |
| Source site blocks scraping | Ask for a dated manual brief or screenshots. A brief becomes `corpus/brief.md` with `method: manual_brief`. |
| Mechanism unclear | Stop at strategy and say what's missing. |
| Image provider key missing | The fallback runs only if its own key is set. Otherwise ask: add a key, switch provider, or use operator assets. |
| Exact-product image without a reference | The provider refuses (exit 2). Get a real product reference image. |
| Proof guard fails | Fix the strategy or copy so every number and quote traces to the corpus. Never edit the guard's allow list without a written reason. |

## Environment

See `.env.example`. Every live key spends money:

```
OPENAI_API_KEY      # default image provider (gpt-image-2.6-flare; IMAGE_TIER=premium → gpt-image-2.6-sunburst)
GEMINI_API_KEY      # Gemini image provider and default fallback
FIRECRAWL_API_KEY   # extraction
BLOOM_API_KEY       # optional Bloom image provider
```

## Memory

Log each meaningful run with `python3 scripts/page-admin.py log-memory --title ... --page-name ... --verdict ...`: pages built, verdicts, blockers, lessons. Keep it short.
