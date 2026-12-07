#!/usr/bin/env python3
"""Landing Page Factory pipeline runner.

Runs the scripted stages (extract, build + proof guard) and pauses with exact
handoff instructions at each stage an agent must author (strategy, brand
profile, copy, visuals, final QA).

Exit codes:
  0  the requested stage finished
  2  paused: an authored stage (or a missing key) needs attention
  3  the QA verdict is blocked (proof guard failed or a hard fail)
  1  error
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import lpf_paths  # noqa: E402
from verdict import read_qa_verdict  # noqa: E402

STAGES = [
    "site-extract",
    "page-strategy",
    "brand-profile",
    "page-copy",
    "page-visuals",
    "page-build",
    "page-qa",
]

EXIT_OK, EXIT_ERROR, EXIT_PAUSED, EXIT_BLOCKED = 0, 1, 2, 3

MANUAL_STAGE_GUIDANCE = {
    "site-extract": {
        "artifacts": ["workspace/brands/[brand]/extract.json", "workspace/brands/[brand]/extract.md", "workspace/brands/[brand]/corpus/"],
        "why": "No brand extract exists and no --url was given. Pass --url, or write a dated manual brief (see skills/site-extract/SKILL.md).",
    },
    "firecrawl-setup": {
        "artifacts": ["FIRECRAWL_API_KEY in the environment or .env"],
        "why": "Firecrawl is not configured. Add FIRECRAWL_API_KEY, or rerun with --allow-basic-extract to accept the low-confidence basic extractor.",
    },
    "page-strategy": {
        "artifacts": ["workspace/pages/[page]/strategy.md", "workspace/pages/[page]/strategy.json"],
        "why": "No strategy yet. Copy and build need mechanism, CTA, claims and a proof inventory with source_refs.",
    },
    "brand-profile": {
        "artifacts": ["workspace/brands/[brand]/profile.md", "workspace/brands/[brand]/palette.json"],
        "why": "The brand profile is missing, or it was written for an older extract (its 'Source extract:' id doesn't match extract.json).",
    },
    "page-copy": {
        "artifacts": ["workspace/pages/[page]/copy.md"],
        "why": "Copy is an authored stage. The builder never writes copy from thin metadata.",
    },
    "page-visuals": {
        "artifacts": ["workspace/pages/[page]/visuals/manifest.json", "workspace/pages/[page]/visuals/*.png|jpg"],
        "why": "No visual package yet. Generate visuals or add operator assets with a manifest.",
    },
    "page-qa": {
        "artifacts": ["workspace/pages/[page]/qa.md (final verdict)"],
        "why": "The builder wrote a QA scaffold (needs-review at best). Run page-qa for the final verdict.",
    },
}


def unique_page_name(base: str, pages: Path) -> str:
    candidate, counter = base, 2
    while (pages / candidate).exists():
        candidate = f"{base}-{counter}"
        counter += 1
    return candidate


def default_page_name(args: argparse.Namespace, pages: Path) -> str:
    parts = []
    if args.brand:
        parts.append(lpf_paths.slugify(args.brand))
    elif args.url:
        parts.append(lpf_paths.slugify(lpf_paths.hostname(args.url).split(".")[0]))
    else:
        parts.append("landing-page")
    if args.audience:
        parts.append(lpf_paths.slugify(args.audience))
    if args.angle:
        parts.append(lpf_paths.slugify(args.angle))
    if not args.audience and not args.angle:
        parts.append("run")
    return unique_page_name("-".join(p for p in parts if p)[:80], pages)


def stage_index(stage: str) -> int:
    return STAGES.index(stage)


def page_artifacts(page: Path, brand: Path | None) -> dict[str, Path | None]:
    b = brand
    return {
        "page_dir": page,
        "brand_dir": b,
        "extract_json": b / "extract.json" if b else None,
        "extract_md": b / "extract.md" if b else None,
        "corpus_index": b / "corpus" / "index.json" if b else None,
        "profile_md": b / "profile.md" if b else None,
        "palette_json": b / "palette.json" if b else None,
        "strategy_json": page / "strategy.json",
        "copy_md": page / "copy.md",
        "visuals_dir": page / "visuals",
        "visual_manifest": page / "visuals" / "manifest.json",
        "meta_json": page / "meta.json",
        "index_html": page / "index.html",
        "qa_md": page / "qa.md",
        "proof_guard": page / "proof-guard.json",
    }


def exists(path: Path | None) -> bool:
    return bool(path) and path.exists()


def visual_package_present(paths: dict) -> bool:
    if exists(paths["visual_manifest"]):
        return True
    vd = paths["visuals_dir"]
    return vd.exists() and any(
        p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"} for p in vd.iterdir() if p.is_file()
    )


def extract_id(paths: dict) -> str | None:
    data = lpf_paths.load_json(paths["extract_json"], {}) if exists(paths["extract_json"]) else {}
    return data.get("extract_id")


def profile_stale(paths: dict) -> bool:
    """profile.md must name the extract it was written from ('Source extract: <id>')."""
    if not exists(paths["profile_md"]) or not exists(paths["palette_json"]):
        return True
    current = extract_id(paths)
    if not current:
        return False
    return current not in paths["profile_md"].read_text(encoding="utf-8")


def extract_matches_url(paths: dict, url: str | None) -> bool:
    if not exists(paths["extract_json"]):
        return False
    if not url:
        return True
    payload = lpf_paths.load_json(paths["extract_json"], {}) or {}
    source = (payload.get("source") or "").strip().lower().rstrip("/")
    return bool(source) and source == url.strip().lower().rstrip("/")


def newest_mtime(paths: list[Path | None]) -> float:
    latest = 0.0
    for p in paths:
        if not p or not p.exists():
            continue
        if p.is_dir():
            for child in p.rglob("*"):
                if child.is_file():
                    latest = max(latest, child.stat().st_mtime)
        else:
            latest = max(latest, p.stat().st_mtime)
    return latest


def build_outputs_stale(paths: dict) -> bool:
    outputs = [paths["meta_json"], paths["index_html"], paths["qa_md"], paths["proof_guard"]]
    if any(not p.exists() for p in outputs):
        return True
    inputs = [
        paths["strategy_json"], paths["copy_md"], paths["profile_md"], paths["palette_json"],
        paths["extract_json"], paths["corpus_index"], paths["visuals_dir"],
    ]
    return newest_mtime(inputs) > min(p.stat().st_mtime for p in outputs)


def summarize(output: str) -> str | None:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1] if lines else None


def run_command(stage: str, cmd: list[str], env: dict[str, str]) -> dict:
    completed = subprocess.run(cmd, env=env, capture_output=True, text=True)
    return {
        "stage": stage,
        "status": "completed" if completed.returncode == 0 else "failed",
        "command": " ".join(cmd),
        "returncode": completed.returncode,
        "stdout": completed.stdout.strip()[-4000:],
        "stderr": completed.stderr.strip()[-4000:],
        "summary": summarize(completed.stderr) if completed.returncode else summarize(completed.stdout),
    }


def handoff(stage: str, page_name: str, brand_slug: str | None, url: str | None) -> dict:
    guidance = MANUAL_STAGE_GUIDANCE[stage]
    artifacts = [a.replace("[page]", page_name).replace("[brand]", brand_slug or "<brand-slug>") for a in guidance["artifacts"]]
    prompt = [f"Run `{stage}` for `{page_name}`."]
    if url and stage in ("page-strategy", "firecrawl-setup", "site-extract"):
        prompt.append(f"Source URL: {url}")
    prompt.append(guidance["why"])
    prompt.append("Write:")
    prompt.extend(f"- {a}" for a in artifacts)
    return {
        "stage": stage,
        "status": "needs-skill",
        "skill": stage if stage in STAGES else None,
        "why": guidance["why"],
        "artifacts": artifacts,
        "prompt": "\n".join(prompt),
    }


def run_extract(args, paths: dict, brand_slug: str, env: dict[str, str]) -> dict:
    scripts = REPO_ROOT / "skills" / "site-extract" / "scripts"
    use_firecrawl = bool(env.get("FIRECRAWL_API_KEY") or env.get("LPF_FIRECRAWL_FIXTURE_DIR"))
    if not use_firecrawl and not args.allow_basic_extract:
        pause = handoff("firecrawl-setup", args.page_name, brand_slug, args.url)
        pause["summary"] = MANUAL_STAGE_GUIDANCE["firecrawl-setup"]["why"]
        return pause
    script = "firecrawl_extract.py" if use_firecrawl else "basic_extract.py"
    cmd = [sys.executable, str(scripts / script), "--url", args.url, "--output", str(paths["brand_dir"])]
    if args.deep:
        cmd.append("--deep")
    result = run_command("site-extract", cmd, env)
    if not use_firecrawl and result["status"] == "completed":
        result["summary"] = "Used the basic extractor (low confidence) because Firecrawl is not configured."
    return result


def run_pipeline(args: argparse.Namespace) -> dict:
    env = lpf_paths.load_env()
    pages = lpf_paths.pages_dir()
    pages.mkdir(parents=True, exist_ok=True)
    args.page_name = args.page_name or default_page_name(args, pages)
    lpf_paths.check_safe_name(args.page_name, "page name")
    page = pages / args.page_name
    page.mkdir(parents=True, exist_ok=True)

    strategy = lpf_paths.load_json(page / "strategy.json", {}) or {}
    brand_slug = strategy.get("brand_slug") or (lpf_paths.brand_slug_from_url(args.url) if args.url else None)
    if args.brand_dir:
        brand = Path(args.brand_dir).resolve()
    elif brand_slug:
        brand = lpf_paths.brand_dir(brand_slug)
    else:
        brand = lpf_paths.resolve_brand_dir(page, strategy)
    paths = page_artifacts(page, brand)
    target = stage_index(args.through)
    results: list[dict] = []

    def done() -> dict:
        return finalize(args, paths, brand_slug, results)

    # 1. site-extract
    need_extract = args.force_extract or not exists(paths["extract_json"]) or not extract_matches_url(paths, args.url)
    if need_extract:
        if not args.url or not brand:
            results.append(handoff("site-extract", args.page_name, brand_slug, args.url))
            return done()
        result = run_extract(args, paths, brand_slug, env)
        results.append(result)
        if result["status"] != "completed":
            return done()
    else:
        results.append({"stage": "site-extract", "status": "completed", "summary": "Brand extract already present and matches the source."})
    if target == stage_index("site-extract"):
        return done()

    # 2..5 authored stages
    if not paths["strategy_json"].exists():
        results.append(handoff("page-strategy", args.page_name, brand_slug, args.url))
        return done()
    if target == stage_index("page-strategy"):
        return done()
    if profile_stale(paths):
        results.append(handoff("brand-profile", args.page_name, brand_slug, args.url))
        return done()
    if target == stage_index("brand-profile"):
        return done()
    if not paths["copy_md"].exists():
        results.append(handoff("page-copy", args.page_name, brand_slug, args.url))
        return done()
    if target == stage_index("page-copy"):
        return done()
    if not visual_package_present(paths):
        results.append(handoff("page-visuals", args.page_name, brand_slug, args.url))
        return done()
    if target == stage_index("page-visuals"):
        return done()

    # 6. build (+ proof guard inside the builder)
    if args.force_build or build_outputs_stale(paths):
        cmd = [
            sys.executable,
            str(REPO_ROOT / "skills" / "page-build" / "scripts" / "build-page.py"),
            "--page-dir", str(page),
            "--brand-dir", str(brand),
        ]
        result = run_command("page-build", cmd, env)
        results.append(result)
        if result["status"] != "completed":
            return done()
    else:
        results.append({"stage": "page-build", "status": "completed", "summary": "Build artifacts are current."})
    if target == stage_index("page-build"):
        return done()

    # 7. QA: the builder only writes a scaffold
    verdict = read_qa_verdict(paths["qa_md"])
    results.append({
        "stage": "page-qa",
        "status": "completed",
        "summary": f"QA verdict: {verdict}. Run the page-qa skill for the final review." if verdict else "Run page-qa.",
    })
    return done()


def finalize(args, paths: dict, brand_slug: str | None, results: list[dict]) -> dict:
    failing = next((r for r in results if r.get("status") == "failed"), None)
    needs = next((r for r in results if r.get("status") == "needs-skill"), None)
    verdict = read_qa_verdict(paths["qa_md"])
    guard = lpf_paths.load_json(paths["proof_guard"], {}) if paths["proof_guard"].exists() else {}

    if failing:
        status, next_stage, code = "failed", failing["stage"], EXIT_ERROR
    elif needs:
        status, next_stage, code = "paused_for_skill", needs["stage"], EXIT_PAUSED
    elif stage_index(args.through) >= stage_index("page-build") and (
        verdict == "blocked" or guard.get("status") == "fail"
    ):
        status, next_stage, code = "blocked", "page-qa", EXIT_BLOCKED
    elif stage_index(args.through) >= stage_index("page-build"):
        status, next_stage, code = "ready_for_review", "page-qa", EXIT_OK
    else:
        status, next_stage, code = "requested_stage_complete", "complete", EXIT_OK

    payload = {
        "page_name": args.page_name,
        "page_dir": str(paths["page_dir"]),
        "brand_slug": brand_slug,
        "brand_dir": str(paths["brand_dir"]) if paths["brand_dir"] else None,
        "source_url": args.url,
        "status": status,
        "next_stage": next_stage,
        "qa_verdict": verdict,
        "proof_guard": guard.get("status"),
        "exit_code": code,
        "stages": results,
    }
    if args.log_memory:
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve().parent / "page-admin.py"),
                "log-memory",
                "--title", args.memory_title or f"Pipeline run: {args.page_name}",
                "--page-name", args.page_name,
                "--stages", ", ".join(r["stage"] for r in results if r.get("status") == "completed") or "none",
                "--verdict", verdict or status,
            ],
            capture_output=True,
            text=True,
        )
    return payload


def format_markdown(payload: dict) -> str:
    lines = [
        f"# Pipeline run: {payload['page_name']}",
        "",
        f"- Status: `{payload['status']}` (exit {payload['exit_code']})",
        f"- Next stage: `{payload['next_stage']}`",
        f"- Page dir: `{payload['page_dir']}`",
    ]
    if payload.get("brand_dir"):
        lines.append(f"- Brand dir: `{payload['brand_dir']}`")
    if payload.get("source_url"):
        lines.append(f"- Source URL: `{payload['source_url']}`")
    if payload.get("proof_guard"):
        lines.append(f"- Proof guard: `{payload['proof_guard']}`")
    if payload.get("qa_verdict"):
        lines.append(f"- QA verdict: `{payload['qa_verdict']}`")
    lines.extend(["", "## Stages"])
    for item in payload["stages"]:
        lines.append(f"- `{item['stage']}`: `{item['status']}`")
        summary = item.get("summary") or item.get("why")
        if summary:
            lines.append(f"  {summary}")
        for artifact in item.get("artifacts") or []:
            lines.append(f"  - `{artifact}`")
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--page-name")
    parser.add_argument("--url")
    parser.add_argument("--brand")
    parser.add_argument("--brand-dir", help="Use this brand directory instead of workspace/brands/<slug>")
    parser.add_argument("--audience")
    parser.add_argument("--angle")
    parser.add_argument("--through", choices=STAGES, default="page-qa", help="Highest stage to run")
    parser.add_argument("--deep", action="store_true", help="Firecrawl deep mode: map the site and scrape proof-heavy pages")
    parser.add_argument("--force-extract", action="store_true")
    parser.add_argument("--force-build", action="store_true")
    parser.add_argument("--allow-basic-extract", action="store_true", help="Accept the low-confidence basic extractor when Firecrawl isn't configured")
    parser.add_argument("--log-memory", action="store_true")
    parser.add_argument("--memory-title")
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    parser.add_argument("--output")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        payload = run_pipeline(args)
    except ValueError as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}), file=sys.stderr)
        return EXIT_ERROR
    rendered = json.dumps(payload, indent=2) if args.format == "json" else format_markdown(payload)
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rendered.rstrip("\n") + "\n", encoding="utf-8")
    else:
        print(rendered)
    return payload["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
