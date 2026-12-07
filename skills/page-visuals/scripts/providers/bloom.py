#!/usr/bin/env python3
"""Bloom adapter (opt-in: IMAGE_PROVIDER=bloom). Port of the old bloom.sh.

Same API calls as before (brands lookup/onboarding, reference uploads by URL,
images/generations, poll). Every call has a timeout; HTTP errors, non-JSON
bodies and non-image downloads are failures, never saved as images (B10).
Bloom has no documented premium model, so the tier is recorded but ignored.

Env: BLOOM_API_KEY (spends money), BLOOM_BRAND_ID (optional),
LPF_BLOOM_API_BASE (default https://www.trybloom.ai/api/v1).
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import quote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import ProviderError, download_image, netguard, run, save_image  # noqa: E402


def api_base(env: dict) -> str:
    return (env.get("LPF_BLOOM_API_BASE") or "https://www.trybloom.ai/api/v1").rstrip("/")


def norm(url: str) -> str:
    if not url:
        return ""
    p = urlparse(url)
    host = (p.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return f"{(p.scheme or 'https').lower()}://{host}{p.path.rstrip('/')}"


class Bloom:
    def __init__(self, env: dict):
        self.base = api_base(env)
        self.key = env.get("BLOOM_API_KEY", "")

    def call(self, method: str, path: str, payload=None, timeout: float = 150) -> dict:
        try:
            _, body = netguard.request_json(method, self.base + path, payload=payload, timeout=timeout,
                                            headers={"Authorization": f"Bearer {self.key}"})
        except netguard.HttpError as exc:
            raise ProviderError(f"Bloom {exc.kind}: {netguard.error_detail(exc)}",
                                metadata={"http_status": exc.status, "path": path.split("?")[0]}) from exc
        if not isinstance(body, dict):
            raise ProviderError("Bloom returned a non-object JSON body")
        return body.get("data") if isinstance(body.get("data"), dict) else {}


def generate(job: dict, env: dict) -> dict:
    if not env.get("BLOOM_API_KEY"):
        raise ProviderError("BLOOM_API_KEY is not set")
    bloom = Bloom(env)
    notes: list[str] = []
    brand_id = env.get("BLOOM_BRAND_ID", "")
    source = job.get("source_url") or ""
    if not brand_id and not source:
        raise ProviderError("Bloom needs --source-url or BLOOM_BRAND_ID")
    if not brand_id:
        brands = (bloom.call("GET", "/brands?limit=100") or {}).get("brands") or []
        matches = [b for b in brands if isinstance(b, dict) and norm(b.get("url", "")) == norm(source)]
        ready = [b for b in matches if b.get("status") == "ready"]
        pick = (ready or matches or [None])[0]
        brand_id = (pick or {}).get("id", "")
    if not brand_id:
        brand_id = bloom.call("POST", "/brands", {"url": source}).get("id", "")
        notes.append("Created a Bloom brand from the source URL.")
    if not brand_id:
        raise ProviderError("Bloom did not return a brand id")
    brand = bloom.call("GET", f"/brands/{quote(brand_id)}?wait=true&timeout=120")
    if brand.get("status") != "ready":
        raise ProviderError(f"Bloom brand is not ready (status: {brand.get('status', 'unknown')})",
                            metadata={"brand_id": brand_id})
    ref_ids = []
    for ref in job.get("refs") or []:
        if isinstance(ref, str) and ref.startswith(("http://", "https://")):
            rid = bloom.call("POST", "/images/uploads", {"imageUrl": ref, "brandSessionId": brand_id}).get("id")
            if rid:
                ref_ids.append(rid)
        else:
            notes.append(f"Local ref skipped (Bloom needs a public URL): {Path(str(ref)).name}")
    payload = {"prompt": job["prompt"], "brandSessionId": brand_id, "aspectRatio": job.get("aspect_ratio") or "1:1",
               "imageSize": "2K", "model": "standard", "variantCount": 1}
    if ref_ids:
        payload["referenceImageIds"] = ref_ids
    if (job.get("tier") or "standard") != "standard":
        notes.append("Bloom exposes no premium model; tier ignored.")
    ids = bloom.call("POST", "/images/generations", payload).get("ids") or []
    if not ids:
        raise ProviderError("Bloom did not return an image id")
    image = bloom.call("GET", f"/images/{quote(str(ids[0]))}?wait=true&timeout=120")
    if image.get("status") != "completed" or not image.get("imageUrl"):
        raise ProviderError(f"Bloom image did not complete (status: {image.get('status', 'unknown')})")
    path = save_image(download_image(image["imageUrl"]), job["output_stem"])
    return {
        "local_path": str(path),
        "model": "bloom-standard",
        "model_tier": "standard",
        "quality": None,
        "provider_metadata": {"brand_id": brand_id, "image_id": image.get("id"), "reference_image_ids": ref_ids,
                              "width": image.get("width"), "height": image.get("height")},
        "notes": notes,
    }


if __name__ == "__main__":
    raise SystemExit(run("bloom", generate))
