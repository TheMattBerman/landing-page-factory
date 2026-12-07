---
name: site-extract
description: "First stage of Landing Page Factory. Turns a website URL (Firecrawl v2, or the stdlib basic fetcher as a flagged downgrade) or a dated manual brief into workspace/brands/<slug>/: extract.json, extract.md, palette.json and the proof corpus the proof guard checks every claim against. Use when the user gives a URL or brief to build a landing page from, says 'extract the brand', 'scrape this site', or when a page needs source evidence refreshed."
---

# Site Extract

Use this when a user gives a site URL and wants a landing page built without a bloated intake process.

This stage does not synthesize. It extracts.

If you cannot trace a claim, proof point, or trust cue back to the source, label it missing or inferred. Do not quietly upgrade it into fact.

## Required inputs

- primary URL, or a manual brief when the site can't be scraped
- optional `--deep` (Firecrawl maps the site and adds pricing / reviews / FAQ / about / product pages to the corpus)

## Operator goal

Build a source record that downstream skills can trust.

That means extracting:
- exact claim language
- exact CTA language
- exact proof points
- visible page patterns
- mechanism language
- trust cues
- visual identity
- category conventions

## Output files

All brand artifacts live in one brand folder, `workspace/brands/<slug>/` (slug = source hostname, dots to dashes):

- `extract.json`: machine record written by the extractor. `offer` and `category` start empty with `missing_flags: ["offer", ...]`; you fill them only from quoted source text.
- `extract.md`: the extractor writes a baseline; you add the inventories below, quoting the corpus.
- `palette.json`: colors and fonts as observed.
- `corpus/<sha8>.md` + `corpus/index.json`: the raw page text, one file per URL, with `{file, url, fetched_at, method}`. **This is the proof corpus.** The proof guard checks every number, quote and proof item on the built page against it. Never edit corpus files by hand.

### Manual brief (no scrape)

When the site can't be scraped, or the user gives facts directly, write them to `workspace/brands/<slug>/corpus/brief.md` with a dated header (who supplied it, when, from what) and add an entry with `"method": "manual_brief"` to `corpus/index.json`. A brief can never produce `verified_source` proof: its facts are `operator_supplied`, and they ship only after the user attests them (`operator_attested: true`, `attested_by`, `attested_at` in the strategy).

## Hard extraction rules

1. Preserve exact language where possible. Quote, do not paraphrase.
2. Tag provenance for every proof item and major claim.
3. Distinguish observed facts from inference.
4. If source signal is thin, say it directly.
5. If mechanism is unclear after extraction, downstream strategy must stop until resolved.

## Required extract structure

```markdown
# Brand Extract: [Brand]
Source URLs:
- [url 1]
- [url 2]
Extracted: [date]
Confidence: high | medium | low

## 1. Brand + category
- Brand name:
- Product category:
- Primary offer:
- Business model:
- Geography / market hints:

## 2. Exact hero language
| Element | Exact text | Source URL | Provenance |
|---|---|---|---|
| Headline | | | verified_source |
| Subheadline | | | verified_source |
| Primary CTA | | | verified_source |
| Secondary CTA | | | verified_source |

## 3. Claim inventory
| Claim | Type | Source URL | Section | Provenance | Proof required? |
|---|---|---|---|---|---|
|  | benefit / mechanism / superiority / social proof / guarantee | | | verified_source / derived_source | yes / no |

## 4. Proof inventory
| Proof item | Class | Exact wording / value | Source URL | Section | Notes |
|---|---|---|---|---|---|
|  | testimonial / stat / review count / logo / press / guarantee | verified_source / derived_source / missing | | | | |

## 5. CTA inventory
| CTA text | Destination guess | Source URL | Above fold? | Notes |
|---|---|---|---|---|

## 6. Mechanism language inventory
- Unique mechanism phrases repeated by the brand
- Product explanation phrases worth preserving
- Failed-alternative language
- Objection-handling language

## 7. Trust cue inventory
- guarantees
- shipping / returns / warranty
- certifications / press / logos
- compliance / safety / authority cues
- category conventions that signal legitimacy

## 8. Page pattern inventory
| Section order | What appears | What it is doing | Worth preserving? |
|---|---|---|---|

## 9. Visual motif inventory
- dominant colors
- font families / classes
- product photography style
- UI / screenshot style if present
- shape language
- density / spacing feel
- trust-critical design conventions

## 10. Audience signals
- who this appears to target
- awareness stage clues
- sophistication clues
- explicit pain language
- explicit desire language

## 11. Missing / weak areas
- missing mechanism details
- unsupported claims
- thin proof
- inaccessible pages
- anything requiring operator decision
```

## JSON contract

`extract.json` must include machine-readable keys for:
- `brand`
- `category`
- `offer`
- `hero_language`
- `claims[]`
- `proof_inventory[]`
- `cta_inventory[]`
- `mechanism_language[]`
- `trust_cues[]`
- `page_patterns[]`
- `visual_motifs[]`
- `audience_signals[]`
- `missing_flags[]`
- `confidence`

## Running the extractor

```bash
python3 skills/site-extract/scripts/firecrawl_extract.py --url https://example.com [--deep --max-pages 4]
python3 skills/site-extract/scripts/basic_extract.py --url https://example.com          # downgrade, low confidence
python3 skills/site-extract/scripts/basic_extract.py --url https://example.com --html-file saved.html  # saved page
```

Both write to `workspace/brands/<slug>/` unless `--output DIR` is given. On any error they print `{"status": "failed", "error": {...}}`, exit non-zero and write no partial `extract.json`.

Firecrawl details: `POST /v2/scrape` with formats `branding`, `markdown`, `links`, `screenshot`. The brand name comes from `branding.brandName`, then `images.logoAlt`, then the page title, then the hostname. The screenshot is downloaded immediately (Firecrawl screenshot URLs expire after 24h). Firecrawl's LLM `json` format is never used for claims or proof: generated text can't be evidence. `--deep` prints a credit estimate, calls `POST /v2/map` once, and scrapes at most `--max-pages` matching pages.

Provider policy: if `FIRECRAWL_API_KEY` is set, use Firecrawl. If it isn't, say so and ask whether to add the key, use the basic extractor (a downgrade: no JS rendering, no branding data), or work from a manual brief. Don't silently substitute WebFetch or other browsing for Firecrawl on a serious run. If a sandbox blocks `api.firecrawl.dev`, say so and suggest running the command locally.

## Fallback behavior

If Firecrawl or scraping fails:
- capture whatever is accessible
- mark blocked sections explicitly
- request operator-provided screenshots or copy for missing trust/proof/mechanism data
- do not fabricate extracted structure as if it were observed

If Firecrawl is blocked by Cowork or another sandbox proxy:
- state that `api.firecrawl.dev` must be allowed by the runtime
- recommend the local preflight command path rather than pretending WebFetch is equivalent

## Stop / continue logic

Continue if:
- offer is identifiable
- CTA is inferable
- at least some proof or trust cues are extractable

Downgrade if:
- proof is weak
- visual identity is partial
- category conventions are unclear

Stop and raise operator if:
- unique mechanism cannot be identified
- source is too thin to separate real claims from marketing fog
- regulated claims appear without clear proof

## Hand-off

After extraction, run the `page-strategy` skill (`skills/page-strategy/SKILL.md`).

Do not jump straight to copy unless the strategy artifact already exists.
