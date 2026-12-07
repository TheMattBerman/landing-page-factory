# Claude instructions

Read `SKILL.md` (pipeline, stage order, exit codes, hard stops) and `AGENTS.md` (boundaries, provenance rules, error handling) before working in this repo or on a page.

When changing the kit itself:

- Keep scripts stdlib-only Python 3.10+, and shell compatible with macOS bash 3.2.
- Never call a paid API in tests. `LPF_OFFLINE=1 python3 evals/run.py` must pass with no keys set.
- The builder never writes `shippable`; only the page-qa stage may, and only when the proof guard passed.
- After changing the builder or the proof guard, run `python3 scripts/build-examples.py` and commit the rebuilt examples, then `python3 scripts/build-examples.py --check`.
- Run `./scripts/check-secrets.sh` before committing.
