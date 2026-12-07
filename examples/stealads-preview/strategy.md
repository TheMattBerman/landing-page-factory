# Strategy: stealads-preview

Built: 2026-12-07 from `brand/corpus/brief.md` (manual brief, dated 2026-12-07) and a Firecrawl capture of https://stealads.ai taken 2026-12-07T18:27:40Z (`brand/capture.json`, `brand/corpus/3549745e.md`). **Demo.**

- **Page type:** saas_app
- **Angle:** start from ads that are already winning in your category
- **Primary CTA:** Get my first ad free -> https://app.stealads.ai/signup (as observed on stealads.ai)
- **Mechanism:** search public Meta ads, find long-running winners, adapt an image ad for your brand; cost preview before any spend

## Proof
- **Testimonials:** the three published on stealads.ai on the capture date, copied verbatim into `brand/testimonials.json` (quote, attribution as shown, `source_url`, `captured_at`) and cross-checked against the HTML blockquotes in the same Firecrawl response. All three ship: Christian Wiens (Founder), Chris L. (GM, fitness brand) and Tom (Early access user). The swearing is kept as published.
- **Early access:** the forbidden list blocks invented early-access offers and pricing ("Get Early Access", "Join Early Access", "Early Access pricing/offer/price") rather than the bare term, so Tom's published attribution can ship.
- **Prices:** the Growth, Scale and Agency plan prices were live on the capture date and are recorded in `proof_inventory` (`pricing-live`), but withheld because they will drift.
- No customer counts or results. The weekly rival numbers on stealads.ai are a product demo, not proof.

## Refreshing the proof
1. Re-capture stealads.ai (Firecrawl scrape, markdown + html), replace `brand/corpus/<sha8>.md` and `brand/capture.json`.
2. Update `brand/testimonials.json` to exactly what the page shows: `quote` (exact), `attribution` (as published), `source_url`, `captured_at` (YYYY-MM-DD). Drop any quote no longer on the site.
3. Keep one `proof_inventory` item per quote: `class: testimonial`, `provenance: verified_source`, `exact_quote`, `attribution`, `source_ref: {url, corpus_file: "testimonials.json", snippet}`, `shippable`.
4. `python3 scripts/build-examples.py stealads-preview`, then `python3 scripts/proof-guard.py --page-dir examples/stealads-preview`.
