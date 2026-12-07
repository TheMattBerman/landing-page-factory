# Strategy: stealads-preview

Built: 2026-12-07 from `brand/corpus/brief.md` (manual brief, dated 2026-12-07). **Demo.**

- **Page type:** saas_app
- **Angle:** start from ads that are already winning in your category
- **Primary CTA:** Get my first ad free -> https://app.stealads.ai/signup (as observed on stealads.ai)
- **Mechanism:** search public Meta ads, find long-running winners, adapt an image ad for your brand; cost preview before any spend

## Proof
None that can ship. A manual brief can't verify proof, so the page has no testimonials, prices, plan tiers, customer counts or results. The v1 example's unattributed quotes, "Early Access" CTA and plan prices were removed.

## Adding real testimonials later
1. Add each one to `brand/testimonials.json`: `quote` (exact), `attribution` (as published), `source_url` (https page where it is published), `captured_at` (YYYY-MM-DD).
2. Add a `proof_inventory` item: `class: testimonial`, `provenance: verified_source`, `exact_quote`, `attribution`, `source_ref: {url, corpus_file: "testimonials.json", snippet}`, `shippable: true`.
3. `python3 scripts/build-examples.py stealads-preview`, then `python3 scripts/proof-guard.py --page-dir examples/stealads-preview`.
