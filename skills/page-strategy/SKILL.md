---
name: page-strategy
description: "Decide what a landing page may say before anyone writes it: mechanism, offer, audience, CTA, allowed and forbidden claims, and a proof inventory where every item carries provenance and a source_ref into the corpus. Writes strategy.md + strategy.json. Mandatory before copy, visuals or build. Use after site-extract, for every new page or variant, or when the user changes angle, audience or offer."
---

# Page Strategy

This is the missing operator layer.

`site-extract` collects facts.
`page-strategy` decides what must be preserved, what can change, what proof is safe to use, and what page type should be built.

No strategy artifact, no page.

## Inputs

Required:
- `workspace/brands/<slug>/extract.md`, `extract.json` and `corpus/` (from site-extract, or a dated manual brief in `corpus/brief.md`)

Optional:
- `workspace/pages/<page>/inputs/stealads-angles.json` or `stealads-ad.json` (see `skills/stealads-angle-intake/SKILL.md`)
- source screenshots
- product images
- existing brand profile
- operator notes about page goal

## Required output

Write both:
- `workspace/pages/<page>/strategy.md` (the reasoning, schema below)
- `workspace/pages/<page>/strategy.json` (what the builder and proof guard read; validated against `schemas/strategy.schema.json`)

## strategy.json shape

```json
{
  "schema": "landing-page-factory/strategy@2",
  "page": "acme-founders-speed",
  "brand": "Acme",
  "brand_slug": "acme-com",
  "page_type": "product_led | saas_app | lead_gen | authority_service | regulated",
  "locale": "en",
  "built": "2026-12-07",
  "angle": "speed",
  "core": {"product": "", "offer": "", "audience": "", "cta_action": "", "cta_destination": "https://…", "conversion_goal": ""},
  "mechanism": {"buyer_job": "", "primary_pain": "", "failed_alternatives": [], "unique_mechanism": ""},
  "claims": {
    "allowed": [{"text": "Holds up to 12 cards", "proof_ids": ["p2"]}],
    "forbidden": ["Invented customer counts"]
  },
  "proof_inventory": [
    {
      "id": "p1",
      "class": "testimonial | stat | pricing | guarantee | logo | award | review_count | other",
      "provenance": "verified_source | derived_source | operator_supplied | placeholder_draft | missing | rival_ad_evidence",
      "exact_quote": "…exact text, for testimonials…",
      "text": "…exact text, for everything else…",
      "attribution": "Name, role",
      "source_ref": {"url": "https://…", "corpus_file": "1a2b3c4d.md", "snippet": "…exact text from the corpus…"},
      "shippable": true
    }
  ],
  "cta_inventory": [
    {"text": "Shop now", "role": "primary", "destination": "https://…"},
    {"text": "See sizes", "role": "secondary", "destination": "https://…/sizes"}
  ],
  "features": ["…"],
  "page_routing": {"required_sections": ["hero", "problem", "mechanism", "features", "proof", "pricing", "faq", "cta_close"]},
  "review_flags": [{"id": "f1", "text": "Confirm the return window", "resolved": false, "resolved_by": null}],
  "proof_guard": {"allow": [{"text": "24/7", "reason": "support hours, not a performance claim"}]},
  "message_match": {"ad_ref": "…", "headline_echo": "…"},
  "demo_notice": "optional banner text for demo pages"
}
```

### Provenance rules (the proof guard enforces them)

- `verified_source`: the exact text is in a scraped corpus file. `source_ref.snippet` must be copied from `corpus/<file>.md` verbatim.
- `derived_source`: a paraphrase of verified items, listed in `derived_from: ["p1"]`. Ships only when it contains no numbers.
- `operator_supplied`: the user said it (a manual brief is always this). Ships only with `operator_attested: true`, `attested_by` and `attested_at`, set when the user confirms it in conversation.
- `placeholder_draft`, `missing`: never ship, never appear on the page.
- `rival_ad_evidence`: from StealAds rival ads. Never proof; it may only shape the angle, hook framing and objection order.
- Every number the copy will use must be the text of a shippable proof item or an allowed claim, and must be in the corpus. Anything else needs a `proof_guard.allow` entry with a written reason (for numbers that aren't claims, like "24/7 support" quoted from the site).
- Review flags clear only when a person sets `resolved: true` and `resolved_by`.

## Strategy schema

```markdown
# Page Strategy: [page-name]
Brand:
Page type:
Built:
Confidence:

## 1. Core decision
- Product / service:
- Offer:
- Audience:
- Awareness stage:
- CTA action:
- CTA destination:
- Conversion goal:

## 2. Mechanism map
- Primary buyer job:
- Primary pain:
- Failed alternatives:
- Unique mechanism:
- Why the mechanism works:
- What must be shown visually:
- What must be explained verbally:

## 3. Claims control
### Allowed claims
- [claim] — provenance class

### Forbidden claims
- [claim]

### Claims requiring proof near them
- [claim]

## 4. Proof plan
| Proof item | Class | Provenance | Where it should appear | Shippable? |
|---|---|---|---|---|

## 5. Preservation plan
### Trust cues to preserve
- 

### Visual conventions to preserve
- 

### Language to preserve
- exact phrases
- category terms buyers expect
- differentiators in source wording

### Deviations allowed
- what can be improved safely

## 6. Page routing
- Recommended page type:
- Hero structure:
- Proof structure:
- CTA strategy:
- Objection strategy:
- Required sections:
- Optional sections:

## 7. Visual requirements
- Visual preservation class: exact product / branded environment / concept support
- Screenshot handling: required / optional / forbidden
- Packaging fidelity needed? yes/no
- UI fidelity needed? yes/no
- Product silhouette fidelity needed? yes/no

## 8. Review flags
- compliance-sensitive claims
- thin proof
- missing CTA destination
- visual asset gaps
- any human approval needed
```

## Routing logic

Use these branches, not vibes.

### Physical product
Use product-led route when:
- product is visible and differentiated
- object form factor or materials matter
- mechanism can be staged visually

Hero must include:
- object clarity
- mechanism cue
- offer block
- trust cue above fold

### SaaS / app
Use screenshot-led route when:
- UI is central to trust or understanding
- claim depends on workflow visibility

Hero must include:
- real or preserved screenshot behavior
- outcome headline
- trust cue
- CTA

### Lead gen / service
Use friction-managed route when:
- user goal is booking, form fill, or consultation

Above fold must include:
- clear CTA destination
- friction reducer
- authority cue

### Regulated / sensitive niche
Use compliance-limited route when:
- health, supplements, finance, legal, or risk-heavy claims appear

Rules:
- strip unsupported claims
- downgrade certainty language
- raise review flag

## Stop / continue logic

Stop if:
- unique mechanism is blank
- CTA action is undefined
- source proof is too weak for proposed claims

Continue with downgrade if:
- proof is partial but enough for a softer page
- visuals are incomplete but can be handled with neutral support graphics

## Hand-off

Downstream order: `brand-profile` (if the brand has no current profile), `page-copy`, `page-visuals`, `page-build`, `page-qa`.

Every downstream skill must read `strategy.json` first, then other artifacts.