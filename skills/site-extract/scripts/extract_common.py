"""Shared writers for the Firecrawl and basic extractors.

Both write the same canonical brand artifacts into a brand directory:

  extract.json      machine-readable source record (no invented fields)
  extract.md        human-readable source record the site-extract skill enriches
  palette.json      colors/fonts as observed (brand-profile may refine)
  corpus/<sha8>.md  raw page text: the proof corpus
  corpus/index.json {entries: [{file, url, fetched_at, method}]}

Everything is staged in a temp dir and moved into place only on success, so a
failed run never leaves a partial extract.json.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import lpf_paths  # noqa: E402,F401
import netguard  # noqa: E402,F401

EXTRACT_SCHEMA = "landing-page-factory/extract@2"


def sha8(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def corpus_file_for(url: str) -> str:
    return f"{sha8(url)}.md"


def clean_brand_name(value: str) -> str:
    import re

    value = (value or "").strip()
    value = re.split(r"\s+[|–—-]\s+|\s*\|\s*", value)[0].strip()
    return value


def fail(kind: str, detail: str, http_status: int | None = None, code: int = 1) -> int:
    print(json.dumps({"status": "failed", "error": {"kind": kind, "detail": detail, "http_status": http_status}}))
    return code


class BrandWriter:
    """Stage brand artifacts in a temp dir, then commit them atomically-ish."""

    def __init__(self, output: Path):
        self.output = output
        self.stage = Path(tempfile.mkdtemp(prefix="lpf-extract-"))
        (self.stage / "corpus").mkdir()
        existing_index = output / "corpus" / "index.json"
        self.entries: list[dict] = []
        if existing_index.exists():
            try:
                self.entries = json.loads(existing_index.read_text(encoding="utf-8")).get("entries", [])
            except json.JSONDecodeError:
                self.entries = []

    def add_corpus(self, url: str, text: str, fetched_at: str, method: str, name: str | None = None) -> str:
        fname = name or corpus_file_for(url)
        (self.stage / "corpus" / fname).write_text(text.rstrip() + "\n", encoding="utf-8")
        self.entries = [e for e in self.entries if e.get("file") != fname]
        self.entries.append({"file": fname, "url": url, "fetched_at": fetched_at, "method": method})
        return fname

    def write_bytes(self, name: str, data: bytes) -> None:
        (self.stage / name).write_bytes(data)

    def corpus_texts(self) -> list[tuple[str, str]]:
        texts = {}
        old = self.output / "corpus"
        for entry in self.entries:
            f = entry["file"]
            staged = self.stage / "corpus" / f
            path = staged if staged.exists() else old / f
            if path.exists():
                texts[f] = path.read_text(encoding="utf-8")
        return sorted(texts.items())

    def extract_id(self) -> str:
        h = hashlib.sha256()
        for name, text in self.corpus_texts():
            h.update(name.encode() + b"\0" + text.encode("utf-8") + b"\0")
        return h.hexdigest()[:12]

    def commit(self, extract: dict, extract_md: str, palette: dict) -> None:
        self.entries.sort(key=lambda e: e["file"])
        lpf_paths.dump_json(self.stage / "corpus" / "index.json", {"entries": self.entries})
        lpf_paths.dump_json(self.stage / "extract.json", extract)
        lpf_paths.dump_json(self.stage / "palette.json", palette)
        (self.stage / "extract.md").write_text(extract_md, encoding="utf-8")
        self.output.mkdir(parents=True, exist_ok=True)
        (self.output / "corpus").mkdir(exist_ok=True)
        for path in sorted(self.stage.rglob("*")):
            if path.is_file():
                rel = path.relative_to(self.stage)
                dest = self.output / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(dest))
        shutil.rmtree(self.stage, ignore_errors=True)

    def abort(self) -> None:
        shutil.rmtree(self.stage, ignore_errors=True)


def render_extract_md(extract: dict) -> str:
    lines = [
        f"# Brand Extract: {extract.get('brand') or 'unknown'}",
        f"Source: {extract.get('source')}",
        f"Fetched: {extract.get('fetched_at')}",
        f"Method: {extract.get('method')}",
        f"Confidence: {extract.get('confidence')}",
        f"Extract id: {extract.get('extract_id')}",
        "",
        "Machine baseline written by the extractor. The site-extract skill adds the claim,",
        "proof, CTA, mechanism and trust-cue inventories below, quoting the corpus exactly.",
        "",
        "## Proof corpus",
    ]
    for f in extract.get("corpus_files", []):
        lines.append(f"- corpus/{f['file']} ({f['url']}, {f['method']})")
    lines += ["", "## Observed metadata"]
    if extract.get("title"):
        lines.append(f"- Title: {extract['title']}")
    if extract.get("meta_description"):
        lines.append(f"- Meta description (SEO text, not the offer): {extract['meta_description']}")
    if extract.get("hero_language", {}).get("headline"):
        lines.append(f"- First heading: {extract['hero_language']['headline']}")
    lines += ["", "## Missing / weak areas"]
    for flag in extract.get("missing_flags", []):
        lines.append(f"- {flag}")
    return "\n".join(lines) + "\n"


def first_heading(markdown: str) -> str:
    for line in markdown.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    return ""


def base_extract(*, brand: str, url: str, method: str, confidence: str, fetched_at: str) -> dict:
    return {
        "schema": EXTRACT_SCHEMA,
        "extract_id": None,
        "brand": brand,
        "brand_slug": lpf_paths.brand_slug_from_url(url),
        "source": url,
        "hostname": lpf_paths.hostname(url),
        "method": method,
        "confidence": confidence,
        "fetched_at": fetched_at,
        "title": "",
        "meta_description": "",
        # Never filled from the meta description (an SEO blurb is not the offer).
        "offer": "",
        "category": "",
        "hero_language": {"headline": ""},
        "claims": [],
        "proof_inventory": [],
        "cta_inventory": [],
        "links": [],
        "missing_flags": ["offer", "category"],
        "logo_url": None,
        "logo_path": None,
        "screenshot_path": None,
        "corpus_files": [],
    }
