---
name: landing-page-factory-orchestrator
description: "Pointer to the Landing Page Factory orchestrator (the repo-root SKILL.md) and home of the pipeline runner and page-admin scripts. Use when the request is about the whole pipeline, variants, reruns, stage order or page package admin."
---

# Landing Page Factory Orchestrator

The orchestrator instructions live in the repo-root `SKILL.md` (two levels up from this file). Read that file and follow it.

This folder keeps the orchestrator's scripts:

- `skills/landing-page-factory-orchestrator/scripts/run-pipeline.py`: runs the scripted stages and pauses at authored ones. Exit codes `0` done, `2` paused, `3` blocked, `1` error.
- `skills/landing-page-factory-orchestrator/scripts/page-admin.py`: `status`, `suggest-name`, `compare-variants`, `log-memory`.

`scripts/run-pipeline.py` and `scripts/page-admin.py` at the repo root are thin wrappers around them.
