---
name: page-visuals
description: "Plan and generate landing page images by preservation class (exact product, branded environment, concept support) with the image provider (OpenAI GPT Image by default, Gemini or Bloom optional, or operator assets) and record every shot in visuals/manifest.json. Use after page-copy, or when the user asks for page images, a new hero, or a different image tier."
---

# Page Visuals

The job is not "make pretty images." The job is to support conversion without visually lying about the thing being sold.

If the product, packaging, UI, or materials need precision, route accordingly.

## Required inputs

1. `$LPF_WORKSPACE/pages/<page>/strategy.json` and `copy.md`
2. The brand folder for the page (`<page>/brand/` or `$LPF_WORKSPACE/brands/<brand_slug>/`): `profile.md`, `palette.json`, `extract.md`
3. Any operator product refs, packaging refs, screenshots or image assets

## Providers

The extracted brand files are the source of truth. A provider's own brand onboarding is support context, never a substitute.

| `IMAGE_PROVIDER` | Models (`--tier standard` / `premium`) | Key | Notes |
|---|---|---|---|
| `openai` (default) | `gpt-image-2.6-flare` / `gpt-image-2.6-sunburst` | `OPENAI_API_KEY` | Local `--ref` images go through `/v1/images/edits`. |
| `gemini` | `gemini-3.1-flash-image` / `gemini-3-pro-image` | `GEMINI_API_KEY` (or `GOOGLE_AI_API_KEY`) | Built in. Response parsing is defensive; verify on first live use. |
| `bloom` (opt-in) | Bloom standard (no premium tier) | `BLOOM_API_KEY` | Onboards the brand from `--source-url`; needs public ref URLs. |
| `command` | whatever your adapter runs | `IMAGE_PROVIDER_COMMAND` | Gets the job JSON path, prints one JSON result. |
| `mock` | deterministic PNG | none | `--dry-run`; evals and examples. No spend. |

`IMAGE_PROVIDER=nano-banana` still works as a deprecated alias for `gemini`.

Rules:

- **Live providers spend money on every call.** Tell the operator which provider and tier will run before generating a batch. Default tier is `standard`; use `premium` only when asked or for the hero.
- The fallback (`IMAGE_FALLBACK_PROVIDER`, default `gemini`) runs only when the primary fails **and** the fallback's key is set. The helper never calls a second paid vendor without its key.
- If no provider key is set, say so and offer: set a key, use `--dry-run` placeholders, or have the operator supply assets. Do not substitute a runtime's built-in image tool.
- `exact_product` shots need a real reference image (`--ref`). Without one the helper exits 2. `--allow-no-reference` exists, but then the image is an invented product and must not be presented as the real thing.

## Provider helper

```bash
python3 skills/page-visuals/scripts/image_provider.py \
  --page-name <page> \
  --shot-id hero-1 \
  --section hero \
  --preservation-class branded_environment \
  --aspect-ratio 16:9 \
  --alt "What the image actually shows" \
  --prompt "<prompt>" \
  [--ref path/to/product.png] [--tier premium] [--model <id>] [--dry-run]
```

(`image-provider.sh` is a thin wrapper.) The helper writes `visuals/<shot-id>.<ext>` with the extension taken from the image bytes and upserts the shot in `visuals/manifest.json`: `shot_id`, `section`, `preservation_class`, `status`, `local_path` (relative), `alt`, `provider`, `model`, `model_tier`, `quality`, `image_sha256`, `fallback` and notes. `page_name` and `shot_id` must match `^[a-z0-9][a-z0-9._-]{0,80}$`.

Exit codes: 0 recorded, 2 needs a reference image, 10 every provider failed (a `failed` entry is still written), 1 usage.

Operator-supplied images: copy them into `visuals/` and add a manifest entry with `status: operator_supplied`, the right `preservation_class` and honest alt text.

Bloom: when you use it, it checks for an existing Bloom brand, onboards from the source URL if needed, and uploads URL refs before generation. Fill weak Bloom brand context from the repo's profile and palette.

## Preservation classes

Every planned visual must be classified before prompting.

### 1. Exact product preservation
Use when the product’s shape, materials, packaging, UI, or industrial design matter to trust or understanding.

Requirements:
- preserve silhouette
- preserve proportions
- preserve material look
- preserve packaging where relevant
- preserve UI/screen content where relevant
- use references whenever available

### 2. Branded environment preservation
Use when the product can sit in a brand-specific context but does not require perfect object fidelity.

Requirements:
- match palette and audience world
- keep brand mood and category realism
- avoid stock-photo staging

### 3. Concept-support visual
Use when the image is explanatory, atmospheric, or background support rather than trust-critical product proof.

Requirements:
- support the mechanism or section job
- stay subordinate to copy
- do not introduce fake product details

## Shot prioritization hierarchy

Generate in this order:
1. proof / mechanism visual
2. product clarity visual
3. lifestyle aspiration visual
4. decorative support visual

If time or budget is limited, drop 4 first.

## Shot plan

Before generating, write `<page>/visuals/index.md`:

```markdown
# Visual plan: <page>

| Shot | Section | Preservation class | Purpose | Required refs | Status |
|---|---|---|---|---|---|
| hero-1 | hero | branded_environment | | | planned |
```

The manifest, not this table, is what the builder reads.

## Prompting rules

Always include:
- intended section and job
- preservation class
- composition requirement
- palette direction
- mood / lighting
- fidelity constraints
- explicit exclusions

### For exact product preservation
Prompt must state:
- preserve object silhouette and proportions
- preserve material finish
- preserve packaging/UI only from reference
- no invented text or altered brand marks
- attach or upload references before generation whenever the provider supports it

### For branded environment
Prompt must state:
- audience context
- authentic use moment
- palette integration through environment, props, wardrobe, or lighting
- no canned stock-photo poses

### For concept-support
Prompt must state:
- section job
- minimalism / abstraction level
- no fake claim-bearing details

## Screenshot / UI handling

If strategy marks screenshot handling as required:
- preserve screenshots or UI references
- do not freehand fake UI precision
- if no real UI assets exist, raise a flag and downgrade the shot plan

## Visual QA rubric

Every generated image must be scored:

| Dimension | Score /10 | Pass threshold |
|---|---:|---:|
| section-fit | | 8 |
| palette fidelity | | 8 |
| silhouette / geometry fidelity | | 8 when applicable |
| material fidelity | | 8 when applicable |
| packaging / UI fidelity | | 8 when applicable |
| composition clarity | | 8 |
| artifact absence | | 9 |
| text artifact absence | | 10 |

Reject and regenerate if any required dimension fails.

## Failure logic

If exact product fidelity is failing repeatedly:
- stop using loose brand-vibe prompts
- require tighter references
- downgrade to preserved photography or operator-provided asset if available
- never fake exactness because the model is struggling

If a provider keeps failing QA:
- try a narrower edit (with `--ref` of the best attempt) before full regeneration
- then try the other built-in provider or `--tier premium`, after telling the operator it costs more
- if every route fails and the shot is trust-critical, require real operator assets

## Concept images on the page

The builder captions `concept_support` images as "Illustration". Their alt text must describe an illustration, never "screenshot of the dashboard" or "real UI" (the proof guard flags that).

## Eval Reference

For scoring criteria and pass thresholds, see `skills/page-qa/references/eval-rubric.md`.

## Hand-off

After visuals are approved, run `page-build`.
