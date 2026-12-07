#!/usr/bin/env python3
"""Validate StealAds intake files before page-strategy reads them.

Checks <page>/inputs/stealads-angles.json and/or inputs/stealads-ad.json (or
explicit --file paths): the expected shape, source "stealads", a retrieved_at
date, and that nothing is marked shippable or given any provenance other than
rival_ad_evidence / stealads_ad. Rival ads are evidence for picking an angle,
never proof for the page. Exit 0 valid, 1 invalid, 2 nothing to check.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ANGLE_FIELDS = {"hook_type": str, "summary": str}
OPTIONAL_ANGLE = {"run_days": (int, float, type(None)), "still_running": (bool, type(None)),
                  "advertiser": (str, type(None)), "ad_ref": (str, type(None))}
ALLOWED_PROVENANCE = {"rival_ad_evidence", "stealads_ad"}


def walk_flags(node, path: str, errors: list[str]) -> None:
    if isinstance(node, dict):
        if node.get("shippable") is True:
            errors.append(f"{path}: marked shippable; StealAds intake is never shippable proof")
        prov = node.get("provenance")
        if prov is not None and prov not in ALLOWED_PROVENANCE:
            errors.append(f"{path}: provenance {prov!r} (only rival_ad_evidence / stealads_ad allowed)")
        for k, v in node.items():
            walk_flags(v, f"{path}.{k}", errors)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk_flags(v, f"{path}[{i}]", errors)


def check_common(data, name: str, errors: list[str]) -> bool:
    if not isinstance(data, dict):
        errors.append(f"{name}: top level must be an object")
        return False
    if data.get("source") != "stealads":
        errors.append(f"{name}: source must be \"stealads\"")
    if not isinstance(data.get("retrieved_at"), str) or len(data.get("retrieved_at", "")) < 10:
        errors.append(f"{name}: retrieved_at (ISO date) is required")
    walk_flags(data, name, errors)
    return True


def check_angles(data, name: str, errors: list[str]) -> None:
    if not check_common(data, name, errors):
        return
    if not isinstance(data.get("sample_note"), str):
        errors.append(f"{name}: sample_note is required (say the results are a capped sample)")
    angles = data.get("angles")
    if not isinstance(angles, list) or not angles:
        errors.append(f"{name}: angles must be a non-empty list")
        return
    for i, a in enumerate(angles):
        if not isinstance(a, dict):
            errors.append(f"{name}.angles[{i}]: must be an object")
            continue
        for field, typ in ANGLE_FIELDS.items():
            if not isinstance(a.get(field), typ) or not a.get(field):
                errors.append(f"{name}.angles[{i}].{field}: required string")
        for field, typ in OPTIONAL_ANGLE.items():
            if field in a and not isinstance(a[field], typ):
                errors.append(f"{name}.angles[{i}].{field}: wrong type")


def check_ad(data, name: str, errors: list[str]) -> None:
    if not check_common(data, name, errors):
        return
    if not isinstance(data.get("ad_ref"), str) or not data.get("ad_ref"):
        errors.append(f"{name}: ad_ref is required")
    if not isinstance(data.get("hook"), str) and not isinstance(data.get("headline"), str):
        errors.append(f"{name}: hook or headline is required")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--page-dir")
    ap.add_argument("--file", action="append", default=[], help="explicit intake file (angles or ad)")
    args = ap.parse_args(argv)
    files = [Path(f) for f in args.file]
    if args.page_dir:
        for name in ("stealads-angles.json", "stealads-ad.json"):
            p = Path(args.page_dir) / "inputs" / name
            if p.exists():
                files.append(p)
    if not files:
        print("nothing to validate (no inputs/stealads-*.json)")
        return 2
    errors: list[str] = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{f.name}: unreadable JSON ({exc})")
            continue
        (check_ad if "angles" not in (data if isinstance(data, dict) else {}) and f.name.endswith("-ad.json")
         else check_angles)(data, f.name, errors)
    if errors:
        print("StealAds intake invalid:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"StealAds intake valid ({len(files)} file(s)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
