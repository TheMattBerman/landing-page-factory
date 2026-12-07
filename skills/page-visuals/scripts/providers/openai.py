#!/usr/bin/env python3
"""OpenAI GPT Image adapter (stdlib urllib, no SDK). Default provider.

Tiers: standard = gpt-image-2.6-flare (fast, default), premium =
gpt-image-2.6-sunburst (most detailed). A local reference image goes through
/v1/images/edits with `image[]`; otherwise /v1/images/generations.
An `exact_product` shot without a reference is refused (exit 2) unless the job
sets allow_no_reference, so the product is never invented from text alone.

Env: OPENAI_API_KEY (spends money), LPF_OPENAI_API_BASE (default
https://api.openai.com; evals point it at a localhost mock).
"""

from __future__ import annotations

import base64
import json
import mimetypes
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import (EXIT_NEEDS_REFERENCE, ProviderError, download_image, local_refs,  # noqa: E402
                     netguard, run, save_image)

MODEL_TIERS = {"standard": "gpt-image-2.6-flare", "premium": "gpt-image-2.6-sunburst"}
DEFAULT_QUALITY = "high"
SIZES = {"16:9": "2048x1152", "4:5": "1024x1280", "9:16": "1152x2048", "1:1": "1024x1024"}


def api_base(env: dict) -> str:
    return (env.get("LPF_OPENAI_API_BASE") or "https://api.openai.com").rstrip("/")


def multipart(fields: dict, files: list[tuple[str, str, str, bytes]]) -> tuple[bytes, str]:
    boundary = "----lpf-" + uuid.uuid4().hex
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for field, filename, mime, data in files:
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
                      f"Content-Type: {mime}\r\n\r\n".encode())
        chunks.append(data + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def image_bytes_from(body) -> bytes:
    if not isinstance(body, dict):
        raise ProviderError("OpenAI response was not a JSON object")
    items = body.get("data") or []
    if not items or not isinstance(items[0], dict):
        raise ProviderError("OpenAI response has no data[0]")
    first = items[0]
    if first.get("b64_json"):
        try:
            return base64.b64decode(first["b64_json"], validate=True)
        except (ValueError, TypeError) as exc:
            raise ProviderError("OpenAI b64_json did not decode") from exc
    if first.get("url"):
        return download_image(first["url"])
    raise ProviderError("OpenAI response has neither b64_json nor url")


def post(url: str, body: bytes, content_type: str, key: str) -> dict:
    headers = {"Authorization": f"Bearer {key}", "Content-Type": content_type, "Accept": "application/json"}
    try:
        _, _, data = netguard.request("POST", url, headers=headers, body=body, timeout=180)
    except netguard.HttpError as exc:
        raise ProviderError(f"OpenAI {exc.kind}: {netguard.error_detail(exc)}",
                            metadata={"http_status": exc.status}) from exc
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderError("OpenAI returned a non-JSON body") from exc


def generate(job: dict, env: dict) -> dict:
    key = env.get("OPENAI_API_KEY", "")
    if not key:
        raise ProviderError("OPENAI_API_KEY is not set")
    tier = job.get("tier") or "standard"
    model = job.get("model") or MODEL_TIERS.get(tier, MODEL_TIERS["standard"])
    quality = job.get("quality") or DEFAULT_QUALITY
    size = SIZES.get(job.get("aspect_ratio") or "", "1024x1024")
    refs = local_refs(job)
    if job.get("preservation_class") == "exact_product" and not refs and not job.get("allow_no_reference"):
        raise ProviderError("exact_product needs a local --ref image of the real product "
                            "(or --allow-no-reference to accept an invented product)", code=EXIT_NEEDS_REFERENCE)
    fields = {"model": model, "prompt": job["prompt"], "size": size}
    if quality != "auto":
        fields["quality"] = quality
    base = api_base(env)
    if refs:
        files = [("image[]", p.name, mimetypes.guess_type(p.name)[0] or "image/png", p.read_bytes()) for p in refs]
        body, ctype = multipart(fields, files)
        endpoint = "/v1/images/edits"
    else:
        body, ctype = json.dumps(fields).encode("utf-8"), "application/json"
        endpoint = "/v1/images/generations"
    payload = post(base + endpoint, body, ctype, key)
    path = save_image(image_bytes_from(payload), job["output_stem"])
    usage = payload.get("usage") if isinstance(payload, dict) else None
    return {
        "local_path": str(path),
        "model": model,
        "model_tier": tier if not job.get("model") else "custom",
        "quality": quality,
        "provider_metadata": {"endpoint": endpoint, "size": size, "reference_count": len(refs), "usage": usage},
    }


if __name__ == "__main__":
    raise SystemExit(run("openai", generate))
