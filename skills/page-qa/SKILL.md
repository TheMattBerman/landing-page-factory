---
name: page-qa
description: "Final gate for a built landing page. Runs the proof guard, scores mechanism, proof, trust, copy, visuals, build quality and anti-slop, and decides shippable, needs-review or blocked. Only this stage may write shippable, and only when the proof guard passed, every dimension passed and no review flag is unresolved. Use after page-build or when the user asks whether a page can ship."
---

# Page QA

This is the final gate. It exists because good-looking pages can still be strategically wrong, untrustworthy, or impossible to ship.

## Required inputs

- `workspace/pages/<page>/strategy.json`, `copy.md`, `index.html`, `meta.json`
- `workspace/pages/<page>/proof-guard.json`, `qa-auto.json` and the `qa.md` scaffold from page-build
- `workspace/pages/<page>/visuals/manifest.json` when present
- `skills/page-build/references/anti-slop.md` and `skills/page-qa/references/eval-rubric.md`

## Step 1: run the proof guard yourself

```bash
python3 scripts/proof-guard.py --page-dir workspace/pages/<page> --json workspace/pages/<page>/proof-guard.json
```

Paste its status line into `qa.md` under `## Proof guard`. If it fails, the verdict is `blocked`. Fix the strategy or copy (never the corpus) and rebuild.

## QA dimensions

Score each 1-10 unless pass/fail is more appropriate.

### 1. Mechanism preservation
- is the unique mechanism visible and understandable?
- does the page explain why this works?
- did aesthetics overpower explanation?

### 2. Proof discipline
- are all stats, testimonials, logos, guarantees, and claims provenance-tagged?
- is anything non-shippable still presented as real?

### 3. Trust cue preservation
- were critical trust conventions preserved?
- were category-legitimacy cues kept intact?

### 4. Copy sharpness
- specificity
- fluff control
- objection coverage
- CTA clarity

### 5. Visual fidelity
- correct preservation class use
- no fake precision where exactness was required
- no obvious artifacts
- provider fallback history is reflected honestly in metadata when relevant

### 6. Build quality
- responsive structure
- contrast
- semantics
- focus states
- alt text

### 7. Anti-slop compliance
- no banned patterns
- anti-slop used without overriding brand fidelity

## Output format

Edit the `qa.md` scaffold the builder wrote. Keep its table and sections; fill in scores (1-10) for the manual dimensions and change `manual` to `pass` or `fail`:

```markdown
| Dimension | Score | Threshold | Result | Notes |
|---|---:|---:|---|---|
| mechanism preservation | 9 | 8 | pass | |
| proof discipline | 10 | 9 | pass | proof guard pass |
| trust cue preservation | | 8 | pass/fail | |
| copy sharpness | | 8 | pass/fail | |
| visual fidelity | | 8 | pass/fail | |
| build quality | | 8 | pass/fail | |
| anti-slop compliance | | 8 | pass/fail | |

## Proof guard
- status: pass

## Verdict
- shippable | needs-review | blocked
```

For the full criteria and thresholds see `skills/page-qa/references/eval-rubric.md`.

## Verdict logic

**blocked** if any of:
- the proof guard failed (invented, untraceable or leaked proof)
- a hard fail in `qa-auto.json` (no CTA, unsafe CTA, no mechanism, no headline, invalid strategy)
- mechanism unclear, CTA path broken, or critical accessibility/rendering issues

**needs-review** if the page is structurally sound but anything below is missing.

**shippable** only if all of these hold:
- `proof-guard.json` status is `pass` (run it yourself, don't trust a stale file)
- every dimension is `pass` (no `fail`, no `manual` left)
- no unresolved review flag: every flag in `meta.json` has `resolved: true` and `resolved_by` (a person, set in `strategy.json`, then rebuild)

Any automated check that disagrees with your verdict wins: `scripts/lib/verdict.py` (used by page-admin and the StealAds handoff) downgrades a `shippable` that fails these rules. Never write shippable to get past a gate.
