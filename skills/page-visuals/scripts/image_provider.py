#!/usr/bin/env python3
"""Generate one landing-page image and record it in visuals/manifest.json.

Providers (IMAGE_PROVIDER, default openai):
  openai   OpenAI GPT Image 2.6 -- tiers: standard = gpt-image-2.6-flare (default),
           premium = gpt-image-2.6-sunburst. Needs OPENAI_API_KEY.
  gemini   Gemini image ("Nano Banana") -- tiers: standard = gemini-3.1-flash-image,
           premium = gemini-3-pro-image. Needs GEMINI_API_KEY (or GOOGLE_AI_API_KEY).
  bloom    Bloom (opt-in). Needs BLOOM_API_KEY. No premium tier.
  command  Your own adapter: IMAGE_PROVIDER_COMMAND gets the job JSON path.
  mock     Deterministic PNG, no network, no spend (evals, --dry-run).
  nano-banana  Deprecated alias for gemini.

Fallback (IMAGE_FALLBACK_PROVIDER, default gemini) runs only when the primary
fails AND the fallback's key is set: no silent paid call to a second vendor.
Live providers spend money on every call.

Exit codes: 0 image recorded, 2 needs a reference image (exact_product),
10 every provider failed (a failed manifest entry is still written), 1 usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))
sys.path.insert(0, str(HERE / "providers"))

import lpf_paths  # noqa: E402
from gemini import MODEL_TIERS as GEMINI_TIERS  # noqa: E402
from openai import MODEL_TIERS as OPENAI_TIERS  # noqa: E402

PROVIDERS = ("openai", "gemini", "bloom", "command", "mock")
ALIASES = {"nano-banana": "gemini", "nanobanana": "gemini", "google": "gemini", "dry-run": "mock"}
KEYS = {
    "openai": ("OPENAI_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_AI_API_KEY"),
    "bloom": ("BLOOM_API_KEY",),
    "command": ("IMAGE_PROVIDER_COMMAND", "NANO_BANANA_COMMAND"),
    "mock": (),
}
CLASSES = ("exact_product", "branded_environment", "concept_support")
RATIOS = ("16:9", "4:5", "9:16", "1:1", "3:2", "4:3")

EPILOG = f"""model tiers:
  openai  standard  {OPENAI_TIERS['standard']}  (default)
  openai  premium   {OPENAI_TIERS['premium']}
  gemini  standard  {GEMINI_TIERS['standard']}
  gemini  premium   {GEMINI_TIERS['premium']}

env: IMAGE_PROVIDER (default openai), IMAGE_FALLBACK_PROVIDER (default gemini),
IMAGE_TIER (default standard). Live providers spend money; mock does not.
"""


def canonical(name: str | None, notes: list[str]) -> str | None:
    if not name:
        return None
    name = name.strip().lower()
    if name in ("none", "off", "false", "0"):
        return None
    if name in ALIASES:
        if name.startswith("nano"):
            notes.append("IMAGE_PROVIDER=nano-banana is deprecated; using the built-in gemini provider.")
        return ALIASES[name]
    return name


def has_key(provider: str, env: dict) -> bool:
    keys = KEYS.get(provider, ())
    return not keys or any(env.get(k) for k in keys)


def run_provider(provider: str, job_path: Path, env: dict) -> tuple[int, dict]:
    if provider not in PROVIDERS:
        return 10, {"provider": provider, "status": "failed", "reason": f"unknown provider {provider!r}"}
    script = HERE / "providers" / (f"{provider}.sh" if provider == "command" else f"{provider}.py")
    cmd = ["bash", str(script)] if provider == "command" else [sys.executable, str(script)]
    child_env = dict(os.environ)
    child_env.update({k: v for k, v in env.items() if k not in os.environ})
    try:
        proc = subprocess.run(cmd + ["generate", str(job_path)], capture_output=True, text=True,
                              env=child_env, timeout=900)
    except subprocess.TimeoutExpired:
        return 10, {"provider": provider, "status": "failed", "reason": "provider timed out"}
    out = proc.stdout.strip()
    try:
        result = json.loads(out.splitlines()[-1]) if out else None
    except json.JSONDecodeError:
        result = None
    if not isinstance(result, dict):
        tail = (proc.stderr.strip().splitlines() or [""])[-1][:200]
        return 10, {"provider": provider, "status": "failed",
                    "reason": f"provider printed non-JSON output (exit {proc.returncode})" + (f": {tail}" if tail else "")}
    code = proc.returncode
    if result.get("status") == "completed" and code == 0:
        path = Path(str(result.get("local_path") or ""))
        if not path.is_file():
            return 10, {**result, "status": "failed", "reason": "provider reported completed but wrote no file"}
    elif code == 0:
        code = 10
    result.setdefault("provider", provider)
    return code, result


def manifest_entry(args, job: dict, result: dict, page_dir: Path, fallback: dict) -> dict:
    local = None
    digest = None
    if result.get("status") == "completed" and result.get("local_path"):
        p = Path(result["local_path"]).resolve()
        local = p.relative_to(page_dir.resolve()).as_posix()
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
    return {
        "shot_id": args.shot_id,
        "section": args.section,
        "preservation_class": args.preservation_class,
        "status": result.get("status", "failed"),
        "local_path": local,
        "alt": args.alt or "",
        "prompt": args.prompt,
        "aspect_ratio": args.aspect_ratio,
        "refs": [Path(r).name if not r.startswith(("http://", "https://")) else r for r in args.ref],
        "provider": result.get("provider"),
        "model": result.get("model"),
        "model_tier": result.get("model_tier"),
        "quality": result.get("quality"),
        "image_sha256": digest,
        "reason": result.get("reason"),
        "fallback": fallback,
        "provider_metadata": result.get("provider_metadata") or {},
        "notes": result.get("notes") or [],
        "generated_at": lpf_paths.utc_now() if not os.environ.get("SOURCE_DATE_EPOCH") else lpf_paths.build_date(),
    }


def write_manifest(page_dir: Path, page_name: str, entry: dict, policy: dict) -> Path:
    path = page_dir / "visuals" / "manifest.json"
    manifest = lpf_paths.load_json(path) or {"shots": []}
    manifest["page_name"] = page_name
    manifest["image_provider_policy"] = policy
    shots = [s for s in manifest.get("shots", []) if s.get("shot_id") != entry["shot_id"]]
    shots.append(entry)
    manifest["shots"] = sorted(shots, key=lambda s: s.get("shot_id", ""))
    lpf_paths.dump_json(path, manifest)
    return path


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--page-name", help="page under $LPF_WORKSPACE/pages/")
    where.add_argument("--page-dir", help="explicit page directory")
    ap.add_argument("--shot-id", required=True)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--preservation-class", required=True, choices=CLASSES)
    ap.add_argument("--section")
    ap.add_argument("--alt", help="alt text for the builder (describe what is shown)")
    ap.add_argument("--aspect-ratio", default="16:9", choices=RATIOS)
    ap.add_argument("--source-url")
    ap.add_argument("--brand-name")
    ap.add_argument("--ref", action="append", default=[], help="reference image path or URL (repeatable)")
    ap.add_argument("--provider", help="override IMAGE_PROVIDER")
    ap.add_argument("--fallback-provider", help="override IMAGE_FALLBACK_PROVIDER ('none' disables)")
    ap.add_argument("--tier", choices=("standard", "premium"), help="override IMAGE_TIER (default standard)")
    ap.add_argument("--model", help="exact model id, overrides the tier")
    ap.add_argument("--quality", default=None, help="OpenAI quality (default high)")
    ap.add_argument("--allow-no-reference", action="store_true",
                    help="let exact_product run without a reference image (the product will be invented)")
    ap.add_argument("--dry-run", action="store_true", help="use the mock provider: no network, no spend")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    env = lpf_paths.load_env()
    try:
        lpf_paths.check_safe_name(args.shot_id, "shot_id")
        if args.page_name:
            lpf_paths.check_safe_name(args.page_name, "page_name")
            page_dir = lpf_paths.page_dir(args.page_name)
        else:
            page_dir = Path(args.page_dir).resolve()
    except ValueError as exc:
        print(json.dumps({"status": "failed", "reason": str(exc)}))
        return 1
    page_name = args.page_name or page_dir.name
    notes: list[str] = []
    primary = "mock" if args.dry_run else canonical(args.provider or env.get("IMAGE_PROVIDER") or "openai", notes)
    fallback = None if args.dry_run else canonical(
        args.fallback_provider if args.fallback_provider is not None else (env.get("IMAGE_FALLBACK_PROVIDER") or "gemini"), notes)
    if fallback == primary:
        fallback = None
    tier = args.tier or env.get("IMAGE_TIER") or "standard"
    if tier not in ("standard", "premium"):
        print(json.dumps({"status": "failed", "reason": f"IMAGE_TIER must be standard or premium, got {tier!r}"}))
        return 1
    if (args.preservation_class == "exact_product" and not args.allow_no_reference
            and not any(r.startswith(("http://", "https://")) or Path(r).is_file() for r in args.ref)):
        print(json.dumps({"shot_id": args.shot_id, "status": "needs_reference",
                          "reason": "exact_product needs --ref with a real product image "
                                    "(or --allow-no-reference to accept an invented product)"}))
        return 2
    visuals = page_dir / "visuals"
    visuals.mkdir(parents=True, exist_ok=True)
    job = {
        "page_name": page_name, "shot_id": args.shot_id, "prompt": args.prompt,
        "preservation_class": args.preservation_class, "section": args.section,
        "aspect_ratio": args.aspect_ratio, "source_url": args.source_url, "brand_name": args.brand_name,
        "refs": [r if r.startswith(("http://", "https://")) else str(Path(r).resolve()) for r in args.ref],
        "tier": tier, "model": args.model, "quality": args.quality,
        "allow_no_reference": args.allow_no_reference,
        "output_stem": str(visuals / args.shot_id),
    }
    with tempfile.TemporaryDirectory(prefix="lpf-img-") as tmp:
        job_path = Path(tmp) / "job.json"
        job_path.write_text(json.dumps(job), encoding="utf-8")
        code, result = run_provider(primary, job_path, env)
        fb = {"attempted": False, "provider": fallback, "reason": None}
        if result.get("status") != "completed" and code != 2:
            if fallback and has_key(fallback, env):
                fb["attempted"] = True
                fb["primary_reason"] = result.get("reason")
                code, result = run_provider(fallback, job_path, env)
                fb["reason"] = result.get("reason") if result.get("status") != "completed" else None
            elif fallback:
                fb["reason"] = f"fallback {fallback} skipped: its API key is not set"
    result["notes"] = notes + list(result.get("notes") or [])
    if result.get("status") != "completed":
        result["status"] = "failed"
    entry = manifest_entry(args, job, result, page_dir, fb)
    write_manifest(page_dir, page_name, entry, {"primary": primary, "fallback": fallback, "tier": tier})
    print(json.dumps({"shot_id": args.shot_id, "status": entry["status"], "provider": entry["provider"],
                      "model": entry["model"], "local_path": entry["local_path"], "reason": entry["reason"],
                      "fallback": fb}, indent=2))
    if entry["status"] == "completed":
        return 0
    return 2 if code == 2 else 10


if __name__ == "__main__":
    raise SystemExit(main())
