# QA Report: ridge-wallet-preview
Generated: 2026-12-07 (builder scaffold; the page-qa stage writes the final verdict)

| Dimension | Score | Threshold | Result | Notes |
|---|---:|---:|---|---|
| mechanism preservation | - | 8 | pass | Mechanism section rendered from copy. |
| proof discipline | - | 9 | pass | Proof guard pass (0 errors). |
| trust cue preservation | - | 8 | manual | Check against strategy.preservation.trust_cues. |
| copy sharpness | - | 8 | manual | Agent review against the rubric. |
| visual fidelity | - | 8 | manual | Check each image against its preservation class. |
| build quality | - | 8 | pass | All automated build checks passed. |
| anti-slop compliance | - | 8 | manual | Review against skills/page-build/references/anti-slop.md. |

## Proof guard
- status: pass

## Hard fails
- None

## Unresolved review flags
- [flag-illustrations] Images are generated illustrations of a generic metal wallet, not the Ridge Wallet. Replace with real product photography before use.
- [flag-live-numbers] Review rating and count are from the 2026-12-07 capture; re-capture before publishing.
- [flag-db44feff] Brand font 'area-normal' is not on the Google Fonts allowlist; the page uses a system font stack. Self-host it if you have a license.
- [flag-ae3d2e39] Brand font 'norwester' is not on the Google Fonts allowlist; the page uses a system font stack. Self-host it if you have a license.

## Automated build checks
- pass: exactly one h1
- pass: html lang set
- pass: header, main and footer present
- pass: :focus-visible style present
- pass: every img has alt, width and height
- pass: no dead in-page anchors
- pass: primary CTA present with a safe destination
- pass: text/background contrast >= 4.5
- pass: muted text contrast >= 4.5
- pass: button text contrast >= 4.5
- pass: no absolute local paths

## Required before ship
1. Run the page-qa skill: score the manual dimensions against skills/page-qa/references/eval-rubric.md.
2. Resolve or accept every review flag (set resolved: true and resolved_by in strategy.json).
3. Only page-qa may change the verdict below, and only to shippable when the proof guard passed and every dimension passed.

## Verdict
- needs-review
