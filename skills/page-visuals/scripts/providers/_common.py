"""Shared helpers for image provider adapters.

Contract: `python3 providers/<name>.py generate JOB.json` prints one JSON object
on stdout and exits 0 on success, non-zero on failure:

  {"provider", "status": "completed"|"failed", "local_path", "model",
   "model_tier", "quality", "reason", "provider_metadata", "notes"}

The adapter writes the image to job["output_stem"] + the extension that matches
the image bytes (never trusting the requested name), and refuses to save
anything that isn't an image (an HTML error page is a failure, not a .jpg).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import lpf_paths  # noqa: E402,F401
import netguard  # noqa: E402,F401

EXIT_FAILED = 10
EXIT_NEEDS_REFERENCE = 2


class ProviderError(Exception):
    def __init__(self, reason: str, *, code: int = EXIT_FAILED, metadata: dict | None = None):
        super().__init__(reason)
        self.reason = reason
        self.code = code
        self.metadata = metadata or {}


def sniff(data: bytes) -> tuple[str, str] | None:
    """Return (extension, mime) for PNG / JPEG / WebP / GIF bytes, else None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png", "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp", "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif", "image/gif"
    return None


def save_image(data: bytes, output_stem: str) -> Path:
    kind = sniff(data)
    if not kind:
        preview = data[:60].decode("utf-8", errors="replace")
        raise ProviderError(f"provider returned bytes that are not an image (starts with {preview!r})")
    path = Path(output_stem + kind[0])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def local_refs(job: dict) -> list[Path]:
    out = []
    for ref in job.get("refs") or []:
        if isinstance(ref, str) and not ref.startswith(("http://", "https://")):
            p = Path(ref)
            if p.is_file() and sniff(p.read_bytes()[:16]):
                out.append(p)
    return out


def download_image(url: str, timeout: float = 120) -> bytes:
    try:
        status, headers, data = netguard.request("GET", url, timeout=timeout, max_bytes=40 * 1024 * 1024)
    except netguard.OfflineError as exc:
        raise ProviderError(str(exc)) from exc
    except netguard.HttpError as exc:
        raise ProviderError(f"image download failed: {exc.kind} {exc.status or ''}".strip()) from exc
    ctype = headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype and not ctype.startswith("image/") and ctype != "application/octet-stream":
        raise ProviderError(f"image download returned content-type {ctype}, not an image")
    return data


def run(provider: str, generate) -> int:
    """CLI entry: `generate JOB.json`. Always prints a JSON result."""
    if len(sys.argv) != 3 or sys.argv[1] != "generate":
        print(json.dumps({"provider": provider, "status": "failed", "reason": f"usage: {provider}.py generate JOB.json"}))
        return 1
    try:
        job = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"provider": provider, "status": "failed", "reason": f"bad job file: {exc}"}))
        return 1
    env = lpf_paths.load_env()
    try:
        result = generate(job, env)
    except ProviderError as exc:
        print(json.dumps({"provider": provider, "status": "failed", "reason": exc.reason,
                          "provider_metadata": exc.metadata, "notes": []}))
        return exc.code
    except netguard.OfflineError as exc:
        print(json.dumps({"provider": provider, "status": "failed", "reason": str(exc), "notes": []}))
        return EXIT_FAILED
    result.setdefault("provider", provider)
    result.setdefault("status", "completed")
    result.setdefault("notes", [])
    result.setdefault("provider_metadata", {})
    print(json.dumps(result))
    return 0
