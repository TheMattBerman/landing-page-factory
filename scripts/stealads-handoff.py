#!/usr/bin/env python3
"""Package a proof-guarded landing page for StealAds (local only: no network, no spend).

Writes <page>/stealads/stealads-handoff.json (schema
landing-page-factory/stealads-handoff@1) and upload-ready image copies in
<page>/stealads/upload/. An agent with the StealAds connector then follows
skills/stealads-handoff/SKILL.md, which previews every credit-spending call
and asks before confirming.

Eligible only when the effective verdict is shippable AND the proof guard
passed. --allow-draft accepts a needs-review page whose guard passed and marks
the handoff qa_verified:false. `offer` is always null: prices and guarantees
are listed as offer_candidates for the agent to ask about, never sent.

Exit codes: 0 handoff written (any status), 1 error, 2 page dir missing.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import lpf_paths  # noqa: E402
import proof_guard  # noqa: E402
import verdict  # noqa: E402

try:  # optional: shrink big images under the connector's inline cap
    from PIL import Image  # type: ignore
except Exception:  # pragma: no cover
    Image = None

SCHEMA = "landing-page-factory/stealads-handoff@1"
# Limits of the StealAds connector's image tools: upload_brand_asset takes
# base64 inline, capped at 512 KiB decoded; register_brand_asset_url imports a
# public HTTPS URL up to 10 MiB.
UPLOAD_MAX_BYTES = 512 * 1024
URL_IMPORT_MAX_BYTES = 10 * 1024 * 1024
CAMPAIGN_SIZES = ["1:1", "4:5", "9:16", "16:9"]
ASSET_TYPES = {"exact_product": "product", "branded_environment": "lifestyle"}
OFFER_CLASSES = ("pricing", "guarantee")
PRICE_RE = re.compile(r"[$€£¥]\s?\d|\b\d+(?:\.\d+)?\s?(?:usd|eur|gbp|dollars?)\b|\bfree\b|\b\d+\s?%\s?off\b", re.I)
CONTENT_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_of(value) -> str:
    if isinstance(value, dict):
        return str(value.get("text") or value.get("name") or value.get("benefit") or "").strip()
    return str(value or "").strip()


def upload_copy(src: Path, dest_dir: Path, stem: str) -> dict:
    data = src.read_bytes()
    ctype = CONTENT_TYPES.get(src.suffix.lower(), "application/octet-stream")
    if len(data) <= UPLOAD_MAX_BYTES:
        dest = dest_dir / f"{stem}{src.suffix.lower()}"
        dest.write_bytes(data)
        return {"path": dest, "content_type": ctype, "bytes": len(data), "ready": True, "note": None}
    if Image is not None:  # pragma: no cover - depends on Pillow
        with Image.open(src) as img:
            rgb = img.convert("RGB")
            for edge in (2048, 1600, 1280, 1024, 800):
                cand = rgb.copy()
                cand.thumbnail((edge, edge))
                for quality in (88, 80, 72, 64):
                    buf = io.BytesIO()
                    cand.save(buf, format="JPEG", quality=quality, optimize=True)
                    if buf.tell() <= UPLOAD_MAX_BYTES:
                        dest = dest_dir / f"{stem}.jpg"
                        dest.write_bytes(buf.getvalue())
                        return {"path": dest, "content_type": "image/jpeg", "bytes": buf.tell(), "ready": True,
                                "note": f"JPEG q{quality}, max edge {edge}px"}
    return {"path": None, "content_type": ctype, "bytes": len(data), "ready": False,
            "note": (f"{len(data)} bytes is over the 512 KiB inline-upload cap and Pillow is not installed. "
                     "Host the page and re-run with --public-base-url, or convert to a JPEG under 512 KiB.")}


def proof_points(strategy: dict, meta: dict, brand_url: str | None) -> list[dict]:
    rendered = {i.get("id") for i in meta.get("proof_items_rendered") or []}
    out = []
    for item in strategy.get("proof_inventory") or []:
        if item.get("id") not in rendered or not proof_guard.renderable(item):
            continue
        ref = item.get("source_ref") or {}
        out.append({
            "id": item.get("id"),
            "class": item.get("class"),
            "text": text_of(item.get("exact_quote") or item.get("text")),
            "attribution": item.get("attribution"),
            "source_url": ref.get("url") or brand_url,
        })
    return out


def prompt_draft(meta: dict, strategy: dict, points: list[dict]) -> str:
    parts = []
    product = text_of((strategy.get("core") or {}).get("product")) or meta.get("brand") or "the product"
    parts.append(f"Ad for {product} that matches this landing page.")
    if meta.get("headline"):
        parts.append(f"Landing page headline (echo its promise): \"{meta['headline']}\".")
    if strategy.get("angle"):
        parts.append(f"Angle: {text_of(strategy['angle'])}.")
    audience = (strategy.get("core") or {}).get("audience")
    if audience:
        aud = ", ".join(audience) if isinstance(audience, list) else str(audience)
        parts.append(f"Audience: {aud}.")
    usable = [p for p in points if p["class"] not in OFFER_CLASSES and p["text"]]
    if usable:
        parts.append("Verified proof you may use verbatim, nothing else: " +
                     " | ".join(f"\"{p['text'][:160]}\"" for p in usable[:3]))
    parts.append("Do not add prices, discounts, numbers, testimonials or claims that are not listed here.")
    return " ".join(parts)


def brand_facts(strategy: dict, renderable_ids: set[str]) -> dict:
    usps, features = [], []
    for claim in (strategy.get("claims") or {}).get("allowed") or []:
        text = text_of(claim)
        ids = claim.get("proof_ids") if isinstance(claim, dict) else None
        if not text or PRICE_RE.search(text):
            continue
        if re.search(r"\d", text) and not (ids and set(ids) <= renderable_ids):
            continue
        usps.append(text)
    for feat in strategy.get("features") or []:
        text = text_of(feat)
        if text and not PRICE_RE.search(text) and not re.search(r"\d", text):
            features.append(text)
    pains = [text_of(p) for p in (strategy.get("pain_points") or (strategy.get("core") or {}).get("pain_points") or [])]
    return {"keyUsps": usps[:8], "painPoints": [p for p in pains if p and not PRICE_RE.search(p)][:8],
            "productFeatures": features[:12]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--page-dir", required=True)
    ap.add_argument("--page-url", help="deployed https URL of this page (for message match)")
    ap.add_argument("--public-base-url", help="https URL where this page directory is hosted (full-res imports)")
    ap.add_argument("--max-assets", type=int, default=3)
    ap.add_argument("--allow-draft", action="store_true", help="accept a needs-review page whose proof guard passed")
    ap.add_argument("--brand-id", help="StealAds brand id, if known")
    args = ap.parse_args(argv)

    page = Path(args.page_dir).resolve()
    if not page.is_dir():
        print(f"error: page dir not found: {page}", file=sys.stderr)
        return 2
    for label, url in (("--page-url", args.page_url), ("--public-base-url", args.public_base_url)):
        if url and not url.startswith("https://"):
            print(f"error: {label} must be https://", file=sys.stderr)
            return 1
    strategy = lpf_paths.load_json(page / "strategy.json") or {}
    meta = lpf_paths.load_json(page / "meta.json") or {}
    guard = lpf_paths.load_json(page / "proof-guard.json") or {}
    brand_dir = lpf_paths.resolve_brand_dir(page, strategy)
    extract = lpf_paths.load_json(brand_dir / "extract.json") if brand_dir else None
    brand_url = (extract or {}).get("url") or (extract or {}).get("source_url")

    ev = verdict.effective_verdict(page)
    reasons: list[str] = []
    qa_verified = ev["effective"] == verdict.VERDICT_SHIP
    if guard.get("status") != "pass":
        reasons.append("proof guard " + ("failed" if guard.get("status") == "fail" else "has not run"))
    if ev["effective"] == verdict.VERDICT_BLOCKED:
        reasons.append("page is blocked")
    elif not qa_verified and not args.allow_draft:
        reasons.append(f"verdict is {ev['effective']}, not shippable")
        reasons.extend(r for r in ev["reasons"] if r not in reasons)
    eligible = not reasons

    out_dir = page / "stealads"
    upload_dir = out_dir / "upload"
    if upload_dir.exists():
        shutil.rmtree(upload_dir)
    points = proof_points(strategy, meta, brand_url) if eligible else []
    renderable_ids = {p["id"] for p in points}

    assets, skipped = [], []
    manifest = lpf_paths.load_json(page / "visuals" / "manifest.json") or {}
    base = (args.public_base_url or "").rstrip("/")
    if eligible:
        upload_dir.mkdir(parents=True, exist_ok=True)
        shots = sorted(manifest.get("shots") or [], key=lambda s: (s.get("preservation_class") != "exact_product",
                                                                   s.get("shot_id") or ""))
        for shot in shots:
            sid = str(shot.get("shot_id") or "")
            cls = shot.get("preservation_class")
            if cls not in ASSET_TYPES:
                skipped.append({"shot_id": sid, "reason": f"{cls} images are illustrations, not brand assets"})
                continue
            if shot.get("status") not in ("completed", "operator_supplied") or not lpf_paths.SAFE_NAME_RE.match(sid):
                skipped.append({"shot_id": sid, "reason": f"status {shot.get('status')}"})
                continue
            src = (page / str(shot.get("local_path") or "")).resolve()
            if not src.is_file() or page not in src.parents:
                skipped.append({"shot_id": sid, "reason": "image file missing"})
                continue
            if len(assets) >= args.max_assets:
                skipped.append({"shot_id": sid, "reason": f"over --max-assets {args.max_assets}"})
                continue
            data = src.read_bytes()
            digest = sha(data)
            up = upload_copy(src, upload_dir, f"{page.name}--{sid}")
            rel = src.relative_to(page).as_posix()
            assets.append({
                "asset_id": sid,
                "asset_type": ASSET_TYPES[cls],
                "preservation_class": cls,
                "source_path": rel,
                "upload_path": up["path"].relative_to(page).as_posix() if up["path"] else None,
                "upload_content_type": up["content_type"],
                "upload_bytes": up["bytes"],
                "upload_ready": up["ready"],
                "upload_note": up["note"],
                "public_url": f"{base}/{rel}" if base and len(data) <= URL_IMPORT_MAX_BYTES else None,
                "idempotency_key": f"lpf-{page.name}-{sid}-{digest[:8]}",
                "image_sha256": digest,
                "description": (shot.get("alt") or f"{sid} from the {meta.get('brand') or 'brand'} landing page")[:2000],
                "tags": ["landing-page-factory", ASSET_TYPES[cls], sid][:20],
            })

    if not eligible:
        status = "not_eligible"
    elif not assets:
        status = "no_eligible_assets"
    else:
        status = "ready"
    cta = meta.get("cta") or {}
    payload = {
        "schema": SCHEMA,
        "created": lpf_paths.build_date(),
        "status": status,
        "reasons": reasons,
        "qa_verified": qa_verified,
        "effective_verdict": ev["effective"],
        "proof_guard": guard.get("status"),
        "page": page.name,
        "brand": {"name": meta.get("brand") or strategy.get("brand"), "source_url": brand_url,
                  "stealads_brand_id": args.brand_id},
        "landing_page": {
            "url": args.page_url,
            "headline": meta.get("headline"),
            "subheadline": meta.get("subheadline"),
            "primary_cta": {"text": cta.get("text"), "destination": cta.get("destination")},
            "angle": strategy.get("angle"),
            "audience": (strategy.get("core") or {}).get("audience"),
            "message_match": strategy.get("message_match"),
        },
        "proof_points": [p for p in points if p["class"] not in OFFER_CLASSES],
        "offer": None,
        "offer_candidates": [p for p in points if p["class"] in OFFER_CLASSES],
        "assets": assets,
        "skipped": skipped,
        "campaign_handoff": {
            "tool": "create_campaign",
            "available_sizes": CAMPAIGN_SIZES,
            "suggested_size": "4:5",
            "product_image_from_asset": next((a["asset_id"] for a in assets if a["asset_type"] == "product"), None),
            "prompt_draft": prompt_draft(meta, strategy, points) if eligible else None,
            "rules": [
                "Run the cost preview (no confirm) first and get the user's explicit yes before confirm:true.",
                "The offer comes only from the user or saved StealAds brand info; offer_candidates are questions, not inputs.",
                "Point the ads at landing_page.url so the ad and page match.",
            ],
        },
        "brand_facts_suggestion": brand_facts(strategy, renderable_ids) if eligible else None,
        "results_path": "stealads/stealads-results.json",
    }
    if status == "not_eligible":
        payload["next_step"] = ("Fix the reasons above (run page-qa, resolve review flags, make the proof guard pass), "
                                "or pass --allow-draft to hand off a needs-review page with a passing proof guard.")
    elif status == "no_eligible_assets":
        payload["next_step"] = ("No exact_product or branded_environment image on this page. Add a real product or "
                                "lifestyle image (concept illustrations are never sent), then re-run.")
    elif not args.page_url:
        payload["next_step"] = "Ask the user for the deployed page URL (--page-url) so the ads can point at it."
    else:
        payload["next_step"] = "Follow skills/stealads-handoff/SKILL.md: pick the brand, upload assets, preview the campaign."
    lpf_paths.dump_json(out_dir / "stealads-handoff.json", payload)
    print(f"{out_dir / 'stealads-handoff.json'}: {status}" + (f" ({'; '.join(reasons)})" if reasons else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
