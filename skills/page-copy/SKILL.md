---
name: page-copy
description: "Write mechanism-preserving, proof-disciplined landing page copy (copy.md) from strategy.json, the brand profile and the extract's language bank. Copy may cite proof only by strategy proof id. Includes a sharpness audit and a mandatory reduction pass. Use after page-strategy and brand-profile, or when the user asks to write or rewrite page copy."
---

# Page Copy

Good landing page copy is not generic persuasion sludge. It is a controlled translation of the mechanism, offer, proof, and objection map into page sections.

If strategy is missing, stop.

## Required inputs

1. `workspace/pages/<page>/strategy.json`
2. `workspace/brands/<slug>/profile.md`
3. `workspace/brands/<slug>/extract.md` and `workspace/brands/<slug>/corpus/` (the language bank)

## Pre-write control block

Before drafting, print and honor:
- Offer
- Unique mechanism
- Allowed claims
- Forbidden claims
- Available proof
- Priority objections
- CTA action
- CTA destination

If any are missing, downgrade or stop.

## Copy rules

1. Mechanism first. A good-looking page that weakens the mechanism is bad copy.
2. Use extracted language where it is strongest.
3. Every section has one job.
4. Do not use unearned certainty.
5. Do not upgrade missing proof into verified proof.
6. Ban empty phrases unless directly quoted from source.

## Hard ban list

Cut these unless there is direct source evidence and a damn good reason:
- elevate
- seamless
- unlock
- next-gen
- cutting-edge
- revolutionize
- transform your business
- premium solution
- game-changer
- innovative platform

## Required section order

The exact layout can vary, but the copy artifact must include:
- strategy snapshot
- hero
- problem / failed alternative
- mechanism / solution
- proof
- objections
- CTA close
- metadata
- sharpness audit

## Required output format

```markdown
# [Page Name] — Copy
Brand:
Generated:
Page type:
Awareness stage:
CTA:

## STRATEGY SNAPSHOT
- Offer:
- Unique mechanism:
- Allowed claims:
- Forbidden claims:
- Proof available:
- Priority objections:

## HERO
### Headline options
1. 
2. 
3. 
Recommended:
Reason:

### Subheadline

### CTA

### Above-fold trust cue

## PROBLEM / FAILED ALTERNATIVE
### Heading
(optional section heading)

Paragraphs separated by blank lines.

- bullet points render as a list

## MECHANISM / SOLUTION
### Heading

Why it works, tied to the failed alternatives.

1. numbered lines render as steps

## FEATURES
(optional; otherwise strategy.features render)
- feature

## PROOF
### Heading
(optional intro; the proof items themselves come from strategy.proof_inventory)

## OBJECTIONS
Q:
A:

## FINAL CTA
### Heading
Closing line.

Friction reducer:

## PAGE METADATA
SEO title:
Meta description:

## SHARPNESS AUDIT
| Dimension | Score /10 | Pass threshold | Notes |
|---|---:|---:|---|
| mechanism clarity | | 8 | |
| specificity | | 8 | |
| proof density | | 7 | |
| objection coverage | | 7 | |
| phrase originality | | 7 | |
| section discipline | | 8 | |
| CTA clarity | | 8 | |

Overall: pass / fail
Required cuts:
- 
```

## Reduction pass

After draft one, force a cut pass:
- remove at least 20 percent of lines that are redundant, generic, or self-congratulatory
- keep or improve clarity while shortening

If the copy is already extremely lean, say so and skip with justification.

## Proof discipline

Copy may only cite proof that exists in `strategy.json`. Mark every sentence that leans on a proof item with its id, `[proof:p3]`. The builder strips the marker; reviewers and the proof guard use it to map sentences back to evidence.

- Every number you write (prices, counts, ratings, durations, percentages, "two million") must be the text of a shippable proof item or an allowed claim, and must be in the source corpus. Otherwise the proof guard blocks the page.
- Quote testimonials exactly. Never paraphrase inside quotation marks.
- `placeholder_draft`, `missing`, `rival_ad_evidence` and unattested `operator_supplied` items never appear in copy.
- The builder reads the sections above by name. The `STRATEGY SNAPSHOT` and `SHARPNESS AUDIT` sections are for review and never render.

## Section guidance

### Hero
Choose the angle by awareness stage and strategy.
Do not lead with vague outcomes if the mechanism is the reason buyers convert.

### Problem
Use buyer pain and failed alternatives from extract or strategy.
No melodrama.

### Mechanism / solution
This is mandatory. If the page cannot explain why the product works, the page is not ready.

### Proof
Best proof handles objections indirectly.
Use specificity.

### Objections
Answer the real blockers, not fake FAQs nobody asked.

### CTA close
Restate the offer and reduce friction.
Only use urgency when it is real.

## Stop / continue logic

Stop if:
- strategy is missing
- unique mechanism is blank
- most proof items are missing but copy depends on them

Continue with downgrade if:
- proof is limited but soft claims still work
- brand voice confidence is medium or low

## Eval Reference

For scoring criteria and pass thresholds, see `skills/page-qa/references/eval-rubric.md`.

## Hand-off

After copy, run the `page-visuals` skill, then `page-build`.