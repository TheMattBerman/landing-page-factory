#!/usr/bin/env python3
"""Gemini image adapter ("Nano Banana"), stdlib only. Built-in alternative/fallback.

Model IDs, confirmed against Google's public model pages on 2026-12-07:
  standard = gemini-3.1-flash-image  (Nano Banana 2, stable)
             https://aistudio.google.com/docs/models/gemini-3.1-flash-image
  premium  = gemini-3-pro-image      (Nano Banana Pro, stable)
             https://aistudio.google.com/docs/models/gemini-3-pro-image
A newer `gemini-nano-banana-2.1` is listed too; pass it with --model to try it.

Request shape follows the documented Interactions API
(POST /v1beta/interactions, header Api-Revision: 2026-05-20). The docs show the
SDK view of the response, not the raw JSON, so the parser accepts both the
documented `steps[].content[]` image parts and the legacy
`candidates[].content.parts[].inlineData` shape. VERIFY ON FIRST LIVE USE.

Env: GEMINI_API_KEY (alias GOOGLE_AI_API_KEY; spends money),
LPF_GEMINI_API_BASE (default https://generativelanguage.googleapis.com).
"""

from __future__ import annotations

import base64
import json
import mimetypes
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (EXIT_NEEDS_REFERENCE, ProviderError, local_refs, netguard, run,  # noqa: E402
                     save_image)

MODEL_TIERS = {"standard": "gemini-3.1-flash-image", "premium": "gemini-3-pro-image"}
API_REVISION = "2026-05-20"
IMAGE_SIZES = {"standard": "2K", "premium": "2K"}


def api_key(env: dict) -> str:
    return env.get("GEMINI_API_KEY") or env.get("GOOGLE_AI_API_KEY") or ""


def api_base(env: dict) -> str:
    return (env.get("LPF_GEMINI_API_BASE") or "https://generativelanguage.googleapis.com").rstrip("/")


def _b64(value) -> bytes | None:
    if isinstance(value, str) and value:
        try:
            return base64.b64decode(value, validate=True)
        except (ValueError, TypeError):
            return None
    return None


def extract_image(body) -> bytes:
    """Find the first image payload in an Interactions or legacy generateContent response."""
    if not isinstance(body, dict):
        raise ProviderError("Gemini response was not a JSON object")
    candidates: list = []
    for step in body.get("steps") or body.get("outputs") or []:
        if isinstance(step, dict):
            candidates.extend(step.get("content") or [])
            candidates.append(step)
    if isinstance(body.get("output_image"), dict):
        candidates.append(body["output_image"])
    for cand in body.get("candidates") or []:
        parts = ((cand or {}).get("content") or {}).get("parts") or []
        for part in parts:
            inline = (part or {}).get("inlineData") or (part or {}).get("inline_data")
            if inline:
                candidates.append({"type": "image", "data": inline.get("data")})
    for item in candidates:
        if isinstance(item, dict) and item.get("type") in ("image", None) and item.get("data"):
            data = _b64(item.get("data"))
            if data:
                return data
    raise ProviderError("Gemini response contained no image data")


def generate(job: dict, env: dict) -> dict:
    key = api_key(env)
    if not key:
        raise ProviderError("GEMINI_API_KEY (or GOOGLE_AI_API_KEY) is not set")
    tier = job.get("tier") or "standard"
    model = job.get("model") or MODEL_TIERS.get(tier, MODEL_TIERS["standard"])
    refs = local_refs(job)
    if job.get("preservation_class") == "exact_product" and not refs and not job.get("allow_no_reference"):
        raise ProviderError("exact_product needs a local --ref image of the real product "
                            "(or --allow-no-reference)", code=EXIT_NEEDS_REFERENCE)
    parts = [{"type": "text", "text": job["prompt"]}]
    for p in refs:
        parts.append({"type": "image", "mime_type": mimetypes.guess_type(p.name)[0] or "image/png",
                      "data": base64.b64encode(p.read_bytes()).decode("ascii")})
    payload = {
        "model": model,
        "input": parts,
        "response_format": {"type": "image", "aspect_ratio": job.get("aspect_ratio") or "1:1",
                            "image_size": IMAGE_SIZES.get(tier, "2K")},
    }
    headers = {"x-goog-api-key": key, "Api-Revision": API_REVISION}
    try:
        _, body = netguard.request_json("POST", api_base(env) + "/v1beta/interactions",
                                        payload=payload, headers=headers, timeout=180)
    except netguard.HttpError as exc:
        raise ProviderError(f"Gemini {exc.kind}: {netguard.error_detail(exc)}",
                            metadata={"http_status": exc.status}) from exc
    path = save_image(extract_image(body), job["output_stem"])
    return {
        "local_path": str(path),
        "model": model,
        "model_tier": tier if not job.get("model") else "custom",
        "quality": None,
        "provider_metadata": {"endpoint": "/v1beta/interactions", "api_revision": API_REVISION,
                              "reference_count": len(refs)},
        "notes": ["Gemini response parsing is defensive; verify the raw shape on first live use."],
    }


if __name__ == "__main__":
    raise SystemExit(run("gemini", generate))
