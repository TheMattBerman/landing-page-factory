#!/usr/bin/env python3
"""Check a built page against its source corpus. Exit 0 on pass, 1 on fail.

  python3 scripts/proof-guard.py --page-dir workspace/pages/<page> [--brand-dir DIR] [--json OUT]

The brand directory defaults to <page>/brand, then workspace/brands/<strategy.brand_slug>.
Prints a one-line summary per finding to stderr and, with --json, writes the
full result (schema landing-page-factory/proof-guard@1). Rules are documented in
scripts/lib/proof_guard.py.
"""

from __future__ import annotations

import argparse
import os
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import lpf_paths  # noqa: E402
import proof_guard  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--page-dir", required=True)
    parser.add_argument("--brand-dir")
    parser.add_argument("--json", dest="json_out", help="Write the full result to this path")
    parser.add_argument("--checked-at", help="Timestamp to record (default: now, or SOURCE_DATE_EPOCH date)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    page_dir = Path(args.page_dir).resolve()
    if not page_dir.is_dir():
        print(f"error: not a directory: {page_dir}", file=sys.stderr)
        return 2
    checked_at = args.checked_at or (lpf_paths.build_date() if os.environ.get("SOURCE_DATE_EPOCH") else lpf_paths.utc_now())
    result = proof_guard.check(page_dir, Path(args.brand_dir).resolve() if args.brand_dir else None, checked_at)
    if args.json_out:
        lpf_paths.dump_json(Path(args.json_out), result)
    if not args.quiet:
        for f in result["findings"]:
            print(f"[{f['severity']}] {f['rule']}: {f['text']} ({f['location']})", file=sys.stderr)
        c = result["counts"]
        print(
            f"proof guard {result['status']}: {c['errors']} error(s), {c['numbers_checked']} numbers, "
            f"{c['quotes_checked']} quotes, {c['proof_items_rendered']}/{c['proof_items']} proof items rendered, "
            f"corpus: {', '.join(result['corpus_files']) or 'none'}"
        )
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
