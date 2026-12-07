#!/usr/bin/env python3
"""Record a real Firecrawl /v2/scrape response as a replay fixture.

  FIRECRAWL_API_KEY=fc-... python3 scripts/record-firecrawl-fixture.py --url https://example.com [--out-dir DIR]

This is the only script that calls Firecrawl outside a pipeline run. It spends
about one credit per call. evals/run.py never invokes it. The fixture is keyed
by sha256 of the canonical request body, exactly as
skills/site-extract/scripts/firecrawl_extract.py looks it up, so
`firecrawl_extract.py --fixture-dir DIR` replays it offline.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "site-extract" / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import lpf_paths  # noqa: E402
import netguard  # noqa: E402
from firecrawl_extract import SCRAPE_ENDPOINT, api_base, body_key, scrape_body  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True)
    parser.add_argument("--out-dir", default=str(ROOT / "evals" / "fixtures" / "firecrawl"))
    parser.add_argument("--secondary", action="store_true", help="Record the markdown+links body used for --deep pages")
    args = parser.parse_args()

    key = lpf_paths.load_env().get("FIRECRAWL_API_KEY")
    if not key:
        print("error: FIRECRAWL_API_KEY is required to record a fixture", file=sys.stderr)
        return 1
    body = scrape_body(args.url, main=not args.secondary)
    try:
        status, response = netguard.request_json(
            "POST", api_base() + SCRAPE_ENDPOINT, payload=body, headers={"Authorization": f"Bearer {key}"}, timeout=90
        )
    except netguard.HttpError as exc:
        print(f"error: Firecrawl {exc.kind}: {netguard.error_detail(exc)}", file=sys.stderr)
        return 1
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{body_key(body)}.json"
    fixture = {
        "request": {"endpoint": SCRAPE_ENDPOINT, "body": body, "recorded_at": lpf_paths.utc_now()},
        "status": status,
        "response": response,
    }
    path.write_text(json.dumps(fixture, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(str(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
