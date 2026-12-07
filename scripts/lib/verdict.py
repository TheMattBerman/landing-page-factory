"""QA verdict and review-flag rules shared by the builder, runner, admin and handoff.

Verdicts: shippable | needs-review | blocked. Legacy "draft only" reads as
needs-review. The builder only ever writes blocked or needs-review; only the
page-qa stage (an agent) may write shippable, and every automated check here
can overrule it.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

VERDICT_BLOCKED = "blocked"
VERDICT_NEEDS_REVIEW = "needs-review"
VERDICT_SHIP = "shippable"
VERDICTS = (VERDICT_SHIP, VERDICT_NEEDS_REVIEW, VERDICT_BLOCKED)


def normalize_verdict(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().strip("`*").lower()
    if v in ("draft only", "draft-only", "draft", "needs review", "needs-review"):
        return VERDICT_NEEDS_REVIEW
    if v in VERDICTS:
        return v
    return v


def read_qa_verdict(path: Path | None) -> str | None:
    if not path or not path.exists():
        return None
    match = re.search(r"^## Verdict\s*\n+\s*-\s*([^\n]+)", path.read_text(encoding="utf-8"), re.M)
    return normalize_verdict(match.group(1)) if match else None


def qa_dimension_results(path: Path | None) -> dict[str, str]:
    """Parse the qa.md dimension table: {dimension: result}."""
    if not path or not path.exists():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and cells[0] and cells[0].lower() not in ("dimension",) and not set(cells[0]) <= set("-: "):
            result = cells[3].lower()
            if result in ("pass", "fail", "manual"):
                out[cells[0].lower()] = result
    return out


def flag_id(text: str) -> str:
    return "flag-" + hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:8]


def normalize_flags(flags) -> list[dict]:
    """Strings become unresolved structured flags. Only a person can resolve one."""
    out: list[dict] = []
    seen: set[str] = set()
    for flag in flags or []:
        if isinstance(flag, str):
            item = {"id": flag_id(flag), "text": flag.strip(), "resolved": False, "resolved_by": None}
        elif isinstance(flag, dict) and flag.get("text"):
            resolved = bool(flag.get("resolved")) and bool(flag.get("resolved_by"))
            item = {
                "id": flag.get("id") or flag_id(flag["text"]),
                "text": str(flag["text"]).strip(),
                "resolved": resolved,
                "resolved_by": flag.get("resolved_by") if resolved else None,
            }
        else:
            continue
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        out.append(item)
    return out


def unresolved(flags) -> list[dict]:
    return [f for f in normalize_flags(flags) if not f["resolved"]]


def load_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def effective_verdict(page_dir: Path) -> dict:
    """What the automated checks allow, regardless of what qa.md claims.

    shippable needs: qa.md says shippable, proof-guard.json status pass, no
    'fail' dimension in qa.md or qa-auto.json, no unresolved review flag in
    meta.json, and no hard fail in qa-auto.json.
    """
    claimed = read_qa_verdict(page_dir / "qa.md")
    guard = load_json(page_dir / "proof-guard.json") or {}
    auto = load_json(page_dir / "qa-auto.json") or {}
    meta = load_json(page_dir / "meta.json") or {}
    reasons: list[str] = []

    if guard.get("status") != "pass":
        reasons.append("proof guard " + ("failed" if guard.get("status") == "fail" else "has not run"))
    if auto.get("hard_fails"):
        reasons.append("hard fails: " + "; ".join(auto["hard_fails"]))
    failing = [d for d, r in qa_dimension_results(page_dir / "qa.md").items() if r == "fail"]
    failing += [d["name"] for d in auto.get("dimensions", []) if d.get("result") == "fail" and d["name"] not in failing]
    if failing:
        reasons.append("failing dimensions: " + ", ".join(failing))
    open_flags = unresolved(meta.get("review_flags"))
    if open_flags:
        reasons.append(f"{len(open_flags)} unresolved review flag(s)")

    blocked = guard.get("status") == "fail" or bool(auto.get("hard_fails")) or claimed == VERDICT_BLOCKED
    if blocked:
        effective = VERDICT_BLOCKED
    elif claimed == VERDICT_SHIP and not reasons:
        effective = VERDICT_SHIP
    else:
        effective = VERDICT_NEEDS_REVIEW
    if claimed == VERDICT_SHIP and effective != VERDICT_SHIP:
        reasons.insert(0, "qa.md says shippable but automated checks disagree")
    return {"claimed": claimed, "effective": effective, "proof_guard": guard.get("status"), "reasons": reasons}
