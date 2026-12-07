#!/usr/bin/env python3
"""Rebuild the committed examples, or check that they rebuild byte for byte.

Each examples/<name>/ is a complete page directory. Inputs live in place
(strategy.json, strategy.md, copy.md, brand/, visuals/, inputs/); the builder
outputs are index.html, meta.json, proof-guard.json, qa-auto.json and qa.md.

  python3 scripts/build-examples.py           # rebuild outputs in place
  python3 scripts/build-examples.py --check   # rebuild in a temp dir and diff

The build date is the strategy's `built` field, so output never depends on
today's date. No network, no spend. Exit 0 ok, 1 mismatch or build failure.
"""

from __future__ import annotations

import argparse
import difflib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import lpf_paths  # noqa: E402

OUTPUTS = ("index.html", "meta.json", "proof-guard.json", "qa-auto.json", "qa.md")
BUILDER = ROOT / "skills" / "page-build" / "scripts" / "build-page.py"


def examples(names: list[str]) -> list[Path]:
    found = sorted(p for p in (ROOT / "examples").iterdir() if p.is_dir() and (p / "strategy.json").exists())
    return [p for p in found if not names or p.name in names]


def build(page: Path) -> tuple[int, str]:
    strategy = lpf_paths.load_json(page / "strategy.json") or {}
    date = strategy.get("built")
    if not date:
        return 1, f"{page.name}: strategy.json has no 'built' date"
    env = {k: v for k, v in __import__("os").environ.items() if not k.startswith("SOURCE_DATE_EPOCH")}
    env["LPF_OFFLINE"] = "1"
    proc = subprocess.run([sys.executable, str(BUILDER), "--page-dir", str(page), "--brand-dir", str(page / "brand"),
                           "--build-date", date], capture_output=True, text=True, env=env)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="rebuild in a temp dir and diff against the committed outputs")
    ap.add_argument("names", nargs="*", help="example names (default: all)")
    args = ap.parse_args(argv)
    pages = examples(args.names)
    if not pages:
        print("no examples found")
        return 1
    failed = 0
    for page in pages:
        if not args.check:
            code, out = build(page)
            print(out)
            failed += code != 0
            continue
        with tempfile.TemporaryDirectory(prefix="lpf-examples-") as tmp:
            work = Path(tmp) / page.name
            shutil.copytree(page, work, ignore=shutil.ignore_patterns(*OUTPUTS, "stealads", "__pycache__"))
            code, out = build(work)
            if code != 0:
                print(f"FAIL {page.name}: build exited {code}\n{out}")
                failed += 1
                continue
            diffs = []
            for name in OUTPUTS:
                want, got = page / name, work / name
                if not want.exists() or not got.exists():
                    diffs.append(f"{name}: {'missing in commit' if not want.exists() else 'not produced'}")
                    continue
                if want.read_bytes() != got.read_bytes():
                    delta = difflib.unified_diff(want.read_text(encoding="utf-8").splitlines(),
                                                 got.read_text(encoding="utf-8").splitlines(),
                                                 f"committed/{name}", f"rebuilt/{name}", lineterm="", n=1)
                    diffs.append(f"{name} differs:\n" + "\n".join(list(delta)[:30]))
            if diffs:
                failed += 1
                print(f"FAIL {page.name}:\n  " + "\n  ".join(diffs))
            else:
                print(f"ok   {page.name}: {len(OUTPUTS)} outputs rebuild byte for byte")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
