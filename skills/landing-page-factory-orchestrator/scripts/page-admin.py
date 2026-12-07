#!/usr/bin/env python3
"""Page package admin: status, naming, variant comparison and run notes."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import lpf_paths  # noqa: E402
from verdict import effective_verdict, read_qa_verdict, unresolved  # noqa: E402


def unique_page_name(base: str, pages: Path) -> str:
    candidate, counter = base, 2
    while (pages / candidate).exists():
        candidate = f"{base}-{counter}"
        counter += 1
    return candidate


def determine_next_stage(state: dict[str, bool]) -> str:
    order = [
        ("extract_json", "site-extract"),
        ("strategy_json", "page-strategy"),
        ("profile_md", "brand-profile"),
        ("palette_json", "brand-profile"),
        ("copy_md", "page-copy"),
        ("visuals_dir", "page-visuals"),
        ("index_html", "page-build"),
        ("proof_guard", "page-build"),
        ("qa_md", "page-qa"),
    ]
    for key, stage in order:
        if not state.get(key):
            return stage
    return "complete"


def readiness(state: dict[str, bool], verdict: str | None, guard: str | None, open_flags: int) -> tuple[int, str]:
    weights = {
        "extract_json": 10, "corpus": 10, "strategy_json": 15, "profile_md": 10, "palette_json": 5,
        "copy_md": 10, "visuals_dir": 5, "index_html": 10, "proof_guard": 10, "qa_md": 5,
    }
    score = sum(w for k, w in weights.items() if state.get(k))
    if guard == "pass":
        score += 10
    score -= min(open_flags, 5) * 2
    if guard == "fail" or verdict == "blocked":
        score = min(score, 59)
    elif verdict != "shippable":
        score = min(score, 89)
    score = max(0, min(100, score))
    label = "ready" if score >= 95 else "near-ready" if score >= 75 else "in-progress" if score >= 50 else "early"
    return score, label


def page_status_payload(page_name: str) -> dict:
    page = lpf_paths.page_dir(page_name)
    strategy = lpf_paths.load_json(page / "strategy.json", {}) or {}
    brand = lpf_paths.resolve_brand_dir(page, strategy)
    meta = lpf_paths.load_json(page / "meta.json", {}) or {}
    guard = (lpf_paths.load_json(page / "proof-guard.json", {}) or {}).get("status")
    state = {
        "extract_json": bool(brand and (brand / "extract.json").exists()),
        "corpus": bool(brand and (brand / "corpus" / "index.json").exists()),
        "profile_md": bool(brand and (brand / "profile.md").exists()),
        "palette_json": bool(brand and (brand / "palette.json").exists()),
        "strategy_json": (page / "strategy.json").exists(),
        "copy_md": (page / "copy.md").exists(),
        "visuals_dir": (page / "visuals").is_dir(),
        "visual_manifest": (page / "visuals" / "manifest.json").exists(),
        "index_html": (page / "index.html").exists(),
        "meta_json": (page / "meta.json").exists(),
        "proof_guard": (page / "proof-guard.json").exists(),
        "qa_md": (page / "qa.md").exists(),
    }
    verdict = read_qa_verdict(page / "qa.md")
    flags = unresolved(meta.get("review_flags") or strategy.get("review_flags"))
    score, label = readiness(state, verdict, guard, len(flags))
    message_match = strategy.get("message_match") or {}
    return {
        "page_name": page_name,
        "page_dir": str(page),
        "brand_dir": str(brand) if brand else None,
        "exists": page.exists(),
        "artifacts": state,
        "next_recommended_stage": determine_next_stage(state),
        "headline": meta.get("headline"),
        "page_type": meta.get("page_type") or strategy.get("page_type"),
        "angle": strategy.get("angle"),
        "ad_ref": message_match.get("ad_ref"),
        "cta_destination": meta.get("cta_destination") or (strategy.get("core") or {}).get("cta_destination"),
        "proof_guard": guard,
        "qa_verdict": verdict,
        "effective_verdict": effective_verdict(page)["effective"] if page.exists() else None,
        "readiness_score": score,
        "readiness_label": label,
        "unresolved_review_flags": [f["text"] for f in flags],
    }


def emit(text: str, output: str | None) -> None:
    if output:
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
    else:
        print(text)


def format_variants(payload: dict) -> str:
    lines = [f"# Variant comparison ({payload['variant_count']})", ""]
    lines.append("| Variant | Readiness | Angle | Ad ref | Headline | Proof guard | QA verdict | Next stage | Open flags |")
    lines.append("|---|---:|---|---|---|---|---|---|---:|")
    for v in payload["variants"]:
        lines.append(
            f"| `{v['page_name']}` | {v['readiness_score']}/100 ({v['readiness_label']}) | {v.get('angle') or '-'} | "
            f"{v.get('ad_ref') or '-'} | {v.get('headline') or '-'} | {v.get('proof_guard') or '-'} | "
            f"{v.get('qa_verdict') or '-'} | {v['next_recommended_stage']} | {len(v['unresolved_review_flags'])} |"
        )
    return "\n".join(lines)


def cmd_suggest_name(args) -> int:
    parts = [lpf_paths.slugify(p) for p in (args.brand, args.audience, args.angle, args.offer) if p]
    base = "-".join(p for p in parts if p)[:80]
    if not base:
        raise SystemExit("Need at least one of --brand, --audience, --angle, or --offer")
    pages = lpf_paths.pages_dir()
    print(json.dumps({"base_name": base, "suggested_name": unique_page_name(base, pages), "pages_dir": str(pages)}, indent=2))
    return 0


def cmd_status(args) -> int:
    print(json.dumps(page_status_payload(args.page_name), indent=2))
    return 0


def cmd_compare(args) -> int:
    pages = lpf_paths.pages_dir()
    names = list(args.page_name or [])
    if args.prefix and pages.exists():
        names += [p.name for p in sorted(pages.iterdir()) if p.is_dir() and p.name.startswith(args.prefix) and p.name not in names]
    if not names:
        raise SystemExit("Provide --page-name at least once or use --prefix")
    variants = sorted(
        (page_status_payload(n) for n in names),
        key=lambda v: (-v["readiness_score"], len(v["unresolved_review_flags"]), v["page_name"]),
    )
    payload = {"variant_count": len(variants), "variants": variants}
    emit(format_variants(payload) if args.format == "markdown" else json.dumps(payload, indent=2), args.output)
    return 0


def cmd_log_memory(args) -> int:
    mem = lpf_paths.memory_dir()
    mem.mkdir(parents=True, exist_ok=True)
    path = mem / f"{datetime.now().strftime('%Y-%m-%d')}.md"
    lines = [f"## {args.title}", ""]
    for label, value in (("Page", args.page_name), ("Brand", args.brand)):
        if value:
            lines.append(f"- {label}: `{value}`")
    for label, value in (("Stages", args.stages), ("Verdict", args.verdict), ("Notes", args.notes)):
        if value:
            lines.append(f"- {label}: {value}")
    lines.append("")
    with path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(json.dumps({"logged_to": str(path), "title": args.title}, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("suggest-name")
    for flag in ("--brand", "--audience", "--angle", "--offer"):
        p.add_argument(flag, default="")
    p.set_defaults(func=cmd_suggest_name)

    p = sub.add_parser("status")
    p.add_argument("--page-name", required=True)
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("compare-variants")
    p.add_argument("--page-name", action="append")
    p.add_argument("--prefix")
    p.add_argument("--format", choices=["json", "markdown"], default="json")
    p.add_argument("--output")
    p.set_defaults(func=cmd_compare)

    p = sub.add_parser("log-memory")
    p.add_argument("--title", required=True)
    for flag in ("--page-name", "--brand", "--stages", "--verdict", "--notes"):
        p.add_argument(flag)
    p.set_defaults(func=cmd_log_memory)

    args = parser.parse_args()
    try:
        return args.func(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
