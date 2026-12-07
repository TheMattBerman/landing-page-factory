---
name: page-build
description: "Assemble the single-file landing page (index.html) from strategy, copy, brand palette and visuals with the deterministic builder, then run the proof guard and write a QA scaffold whose verdict is never better than needs-review. Use after page-visuals, or whenever strategy, copy or visuals changed and the page must be rebuilt."
---

# Page Build

Build quality comes after strategic fidelity, not before it. This stage is scripted: the builder is deterministic and never writes copy, CTAs or proof of its own.

## Required inputs

1. `workspace/pages/<page>/strategy.json` (validated against `schemas/strategy.schema.json`)
2. `workspace/pages/<page>/copy.md`
3. `workspace/brands/<slug>/palette.json` and `workspace/brands/<slug>/corpus/`
4. `workspace/pages/<page>/visuals/` with `manifest.json` (images without a manifest are treated as illustrative)
5. `skills/page-build/references/anti-slop.md`

If strategy or copy is missing, stop and route back.

## Run it

```bash
python3 skills/page-build/scripts/build-page.py --page-dir workspace/pages/<page> [--brand-dir DIR] [--build-date YYYY-MM-DD] [--public-base-url https://...]
```

It writes `index.html`, `meta.json`, `proof-guard.json`, `qa-auto.json` and a `qa.md` scaffold, and prints the verdict.

What the builder does:

- **One shared template for every page type.** Sections render only when they have content. Order comes from `strategy.page_routing.required_sections`; a required section without content is skipped and becomes a review flag. Product-led and SaaS differ only in the hero media treatment (SaaS gets a framed device bezel).
- **Brand styling** from `palette.json`: `colors.primary` (or `accent`), `background`, `textPrimary`. Text and button colors are checked for WCAG AA and corrected (with a review flag) if they fail. Fonts load from Google Fonts only when the family is in `skills/page-build/references/google-fonts.txt`; otherwise a system stack plus a review flag.
- **`<html lang>`** from `strategy.locale` (default `en`). One `<h1>`, skip link, `<header>`/`<main>`/`<footer>`, `:focus-visible` styles, nav links only to sections that rendered.
- **Images** get `width`/`height`, the hero gets `fetchpriority="high"`, alt text comes from the manifest's `alt`. `concept_support` images carry `data-illustrative="true"` and a visible "Illustration" caption. `og:image` is written only with an absolute `--public-base-url`.
- **CTAs** come only from `strategy.cta_inventory` (button text may come from copy). No CTA or an unsafe scheme (anything but https, http, mailto, tel, #anchor) is a hard fail. The secondary CTA renders only with its own destination.
- **Proof** renders only when the item may ship (`verified_source`, attested `operator_supplied`, non-numeric `derived_source`). `[proof:<id>]` markers in copy are stripped.
- **Review flags** go to `qa.md` and `meta.json`, never onto the page.
- **Proof guard** (`scripts/proof-guard.py` rules) runs on the written HTML.

## Verdict rules

The scaffold verdict is `blocked` when there is a hard fail, the proof guard failed, or an automated dimension (mechanism, proof discipline, build quality) failed. Otherwise it is `needs-review`. **The builder never writes shippable.** Only `skills/page-qa/SKILL.md` can.

## Preservation hierarchy (for the agent choosing inputs)

1. trust-critical category conventions
2. mechanism communication
3. brand visual identity
4. layout rhythm
5. anti-slop taste, only where it doesn't distort 1-4

Load `skills/page-build/references/anti-slop.md` when reviewing the result.

## Output

- `workspace/pages/<page>/index.html`
- `workspace/pages/<page>/meta.json` (schema `schemas/meta.schema.json`)
- `workspace/pages/<page>/proof-guard.json` (schema `schemas/proof-guard.schema.json`)
- `workspace/pages/<page>/qa-auto.json` and `qa.md`

Then run page-qa. A build without QA is incomplete.
