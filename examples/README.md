# Examples

Each folder is a complete page directory, rebuilt by `scripts/build-examples.py` and checked byte for byte in CI (`--check`). Inputs sit in place (`strategy.json`, `strategy.md`, `copy.md`, `brand/`, `visuals/`); the builder writes `index.html`, `meta.json`, `proof-guard.json`, `qa-auto.json` and `qa.md`. Both pass the proof guard and are `needs-review`, with their open review flags listed in `qa.md`.

- `ridge-wallet-preview/`: built from the text of https://ridge.com/products/aluminum-gunmetal, captured with a plain curl GET on 2026-12-07 (`brand/capture.json`, `brand/corpus/`). Only claims in that capture are on the page; the sale price is recorded but withheld. The two images are illustrations, not Ridge product photos. Not affiliated with or endorsed by Ridge.
- `stealads-preview/`: a demo built from a dated manual brief (`brand/corpus/brief.md`) plus a Firecrawl capture of https://stealads.ai on 2026-12-07 (`brand/capture.json`, `brand/corpus/`). The testimonials are the ones published on stealads.ai, verbatim in `brand/testimonials.json` with source URL and capture date; two ship, one is withheld (see `strategy.md`). Plan prices were captured but withheld; no results or customer counts.

Don't copy proof from an example into a real page. Proof comes from your own brand's corpus.
