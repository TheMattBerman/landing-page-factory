# Setup and troubleshooting

Install and usage are in `README.md`. This page is for when something doesn't work.

## Check the install

```bash
./doctor.sh
```

It reports Python, the workspace path, which keys are set (each one can spend money), the image provider and tier, and whether the scripts compile. Missing keys are warnings, not failures: you can build pages with operator-supplied images and the basic extractor.

## Common problems

| Symptom | Cause | Fix |
|---|---|---|
| `run-pipeline.py` exits 2 at `site-extract` with "firecrawl-setup" | No `FIRECRAWL_API_KEY` | Set the key in `.env`, or rerun with `--allow-basic-extract` (lower confidence). |
| Exit 2 at `brand-profile` saying the profile is stale | `profile.md` doesn't mention the current `extract_id` | Re-run the brand-profile stage; the profile must include `Source extract: <extract_id>`. |
| Exit 3, verdict `blocked` | The proof guard failed | Read `proof-guard.json` in the page folder. Each finding names the rule and the text. Fix the copy or strategy, or add the source to the corpus; never mark an invented item verified. |
| `number_untraced` for a number you know is true | The number isn't in the saved corpus | Re-extract (with `--deep` if it's on another page), or add the item as `operator_supplied` with `operator_attested`, `attested_by` and `attested_at`. |
| Image helper exits 2 | `exact_product` shot without a reference | Pass `--ref path/to/real-product.jpg`. |
| Image helper exits 10 | Every provider failed | Check the `reason` and `fallback` fields it printed and in `visuals/manifest.json`. The fallback only runs when its key is set. |
| Pages land in an unexpected folder | Workspace resolution | Set `LPF_WORKSPACE=/path/to/workspace`. `python3 scripts/page-admin.py status --page-name X` prints the page path. |
| `check-secrets.sh` fails | A real-looking key is tracked or staged | Remove it from the file and from the index (`git rm --cached`), and rotate the key. |
| Cowork can't find a reference file | Only part of the repo was uploaded | Upload the whole repo, or the `skills/` tree. References live inside each skill folder. |

## Recording a Firecrawl fixture (optional, spends about 1 credit)

```bash
FIRECRAWL_API_KEY=fc-... python3 scripts/record-firecrawl-fixture.py --url https://example.com
```

The recording replays offline with `firecrawl_extract.py --fixture-dir evals/fixtures/firecrawl` or `LPF_FIRECRAWL_FIXTURE_DIR`.

## Offline and test runs

- `LPF_OFFLINE=1` blocks every non-localhost request.
- `python3 evals/run.py` runs the full offline suite.
- `--dry-run` on the image helper uses the mock provider.
