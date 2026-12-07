#!/usr/bin/env python3
"""Mock image provider: a deterministic PNG keyed by sha256(prompt). No network, no spend.

Used by evals and --dry-run. LPF_MOCK_IMAGE_WIDTH (default 1) sets the width;
the height follows the job's aspect ratio. Width 1 gives a 1x1 solid color; a
wider image is a vertical two-color gradient derived from the same hash.
"""

from __future__ import annotations

import hashlib
import os
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _common import run, save_image  # noqa: E402

RATIOS = {"1:1": (1, 1), "16:9": (16, 9), "4:5": (4, 5), "9:16": (9, 16), "3:2": (3, 2), "4:3": (4, 3)}


def png(width: int, height: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> bytes:
    rows = []
    for y in range(height):
        t = y / max(1, height - 1)
        color = bytes(round(a + (b - a) * t) for a, b in zip(top, bottom))
        rows.append(b"\x00" + color * width)
    raw = b"".join(rows)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def generate(job: dict, env: dict) -> dict:
    digest = hashlib.sha256(job["prompt"].encode("utf-8")).digest()
    width = max(1, int(os.environ.get("LPF_MOCK_IMAGE_WIDTH", "1") or 1))
    rw, rh = RATIOS.get(job.get("aspect_ratio") or "1:1", (1, 1))
    height = 1 if width == 1 else max(1, round(width * rh / rw))
    top, bottom = tuple(digest[0:3]), tuple(digest[3:6])
    if width == 1:
        bottom = top
    path = save_image(png(width, height, top, bottom), job["output_stem"])
    return {
        "local_path": str(path),
        "model": "mock",
        "model_tier": job.get("tier"),
        "quality": None,
        "provider_metadata": {"sha256_prompt": hashlib.sha256(job["prompt"].encode()).hexdigest(), "width": width, "height": height},
        "notes": ["mock provider: deterministic image, not a real render"],
    }


if __name__ == "__main__":
    raise SystemExit(run("mock", generate))
