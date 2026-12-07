#!/usr/bin/env python3
"""Firecrawl v2 brand extractor (stdlib only).

  python3 firecrawl_extract.py --url https://example.com --output workspace/brands/example-com [--deep --max-pages 4]

Calls POST {LPF_FIRECRAWL_API_BASE:-https://api.firecrawl.dev}/v2/scrape with
formats branding + markdown + links + screenshot, and writes the canonical brand
artifacts (see extract_common.py). The raw markdown becomes the proof corpus.
Firecrawl's LLM `json` format is deliberately not used: generated text can't be
evidence.

--deep calls POST /v2/map on the origin, picks up to --max-pages URLs that look
like pricing / reviews / testimonials / FAQ / about / product pages, and adds
each page's markdown to the corpus.

Replay: --fixture-dir DIR (or LPF_FIRECRAWL_FIXTURE_DIR) answers each request
from DIR/<sha256(canonical request body)>.json instead of the network.
Record fixtures with scripts/record-firecrawl-fixture.py.

Errors print a JSON object {"status": "failed", "error": {...}} and exit 1;
no partial extract.json is written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_common import (  # noqa: E402
    BrandWriter,
    base_extract,
    clean_brand_name,
    fail,
    first_heading,
    lpf_paths,
    netguard,
    render_extract_md,
)

DEFAULT_API = "https://api.firecrawl.dev"
SCRAPE_ENDPOINT = "/v2/scrape"
MAP_ENDPOINT = "/v2/map"
DEEP_PATTERN = re.compile(r"pricing|review|testimonial|faq|about|product", re.I)


class FirecrawlError(Exception):
    def __init__(self, kind: str, detail: str, http_status: int | None = None):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail, self.http_status = kind, detail, http_status


def scrape_body(url: str, *, main: bool = True) -> dict:
    formats = ["branding", "markdown", "links", "screenshot"] if main else ["markdown", "links"]
    return {"url": url, "formats": formats, "onlyMainContent": False, "timeout": 30000}


def map_body(origin: str) -> dict:
    return {"url": origin, "limit": 200}


def body_key(body: dict) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def api_base() -> str:
    return (os.environ.get("LPF_FIRECRAWL_API_BASE") or DEFAULT_API).rstrip("/")


class Client:
    def __init__(self, api_key: str | None, fixture_dir: Path | None):
        self.api_key = api_key
        self.fixture_dir = fixture_dir
        self.calls: list[dict] = []

    def post(self, endpoint: str, body: dict) -> tuple[dict, dict]:
        """Return (payload, meta). meta carries provenance (fixture path, recorded_at)."""
        if self.fixture_dir:
            path = self.fixture_dir / f"{body_key(body)}.json"
            self.calls.append({"endpoint": endpoint, "fixture": path.name})
            if not path.exists():
                raise FirecrawlError(
                    "fixture_missing",
                    f"no fixture {path.name} for {endpoint} {body.get('url')}; record one with scripts/record-firecrawl-fixture.py",
                )
            fixture = json.loads(path.read_text(encoding="utf-8"))
            status = int(fixture.get("status", 200))
            payload = fixture.get("response") or {}
            if status >= 400:
                raise FirecrawlError("api_error", str(payload.get("error") or payload)[:500], status)
            meta = {"fixture": path.name, "recorded_at": (fixture.get("request") or {}).get("recorded_at")}
            return self._check(payload, status), meta

        if not self.api_key:
            raise FirecrawlError("missing_api_key", "FIRECRAWL_API_KEY is not set")
        if any(ch in self.api_key for ch in "\r\n\t\x00 "):
            raise FirecrawlError("missing_api_key", "FIRECRAWL_API_KEY contains whitespace or control characters")
        url = api_base() + endpoint
        self.calls.append({"endpoint": endpoint, "url": url})
        try:
            status, payload = netguard.request_json(
                "POST", url, payload=body, headers={"Authorization": f"Bearer {self.api_key}"}, timeout=60
            )
        except netguard.OfflineError as exc:
            raise FirecrawlError("offline", str(exc)) from exc
        except netguard.HttpError as exc:
            kind = {"http_error": "api_error"}.get(exc.kind, exc.kind)
            raise FirecrawlError(kind, netguard.error_detail(exc), exc.status) from exc
        return self._check(payload, status), {"fixture": None, "recorded_at": None}

    @staticmethod
    def _check(payload, status: int) -> dict:
        if not isinstance(payload, dict) or payload.get("success") is False:
            detail = payload.get("error") if isinstance(payload, dict) else "non-object response"
            raise FirecrawlError("api_unsuccessful", str(detail)[:500], status)
        return payload


def brand_name(branding: dict, metadata: dict, url: str) -> str:
    candidates = [
        branding.get("brandName"),
        (branding.get("images") or {}).get("logoAlt"),
        metadata.get("title") or metadata.get("ogTitle") or metadata.get("og:title"),
    ]
    for value in candidates:
        cleaned = clean_brand_name(str(value or ""))
        if cleaned:
            return cleaned
    return lpf_paths.hostname(url).split(".")[0] or "brand"


def normalize_links(links) -> list[dict]:
    out = []
    for item in links or []:
        if isinstance(item, str):
            out.append({"url": item, "text": ""})
        elif isinstance(item, dict) and item.get("url"):
            out.append({"url": item["url"], "text": str(item.get("title") or item.get("text") or "")})
    return out[:200]


def download(url: str | None, writer: BrandWriter, stem: str, notes: list[str]) -> str | None:
    """Optional download; skipped quietly when offline. Returns the local file name."""
    if not url or not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return None
    if not netguard.allowed(url):
        notes.append(f"{stem} not downloaded (offline run)")
        return None
    try:
        status, headers, data = netguard.request("GET", url, timeout=20, max_bytes=10 * 1024 * 1024)
    except netguard.HttpError as exc:
        notes.append(f"{stem} download failed: {exc.kind}")
        return None
    ctype = headers.get("content-type", "").split(";")[0].strip().lower()
    ext = {
        "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp",
        "image/svg+xml": ".svg", "image/x-icon": ".ico", "image/vnd.microsoft.icon": ".ico",
    }.get(ctype)
    if not ext:
        notes.append(f"{stem} download skipped: content-type {ctype or 'unknown'} is not an image")
        return None
    name = stem + ext
    writer.write_bytes(name, data)
    return name


def origin_of(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def pick_deep_urls(map_payload: dict, primary: str, max_pages: int) -> list[str]:
    raw = map_payload.get("links") or (map_payload.get("data") or {}).get("links") or []
    urls = []
    host = urlparse(primary).netloc
    for item in raw:
        u = item.get("url") if isinstance(item, dict) else item
        if not isinstance(u, str) or urlparse(u).netloc != host:
            continue
        if u.rstrip("/") == primary.rstrip("/") or u in urls:
            continue
        if DEEP_PATTERN.search(urlparse(u).path):
            urls.append(u)
    return urls[: max(0, max_pages)]


def run(args: argparse.Namespace) -> int:
    env = lpf_paths.load_env()
    fixture_dir = args.fixture_dir or env.get("LPF_FIRECRAWL_FIXTURE_DIR")
    client = Client(env.get("FIRECRAWL_API_KEY"), Path(fixture_dir).resolve() if fixture_dir else None)
    url = args.url.strip()
    if urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
        return fail("bad_url", f"not an http(s) URL: {url!r}")
    output = Path(args.output).resolve() if args.output else lpf_paths.brand_dir(lpf_paths.brand_slug_from_url(url))

    if args.deep:
        print(
            f"Deep mode: 1 scrape + 1 map + up to {args.max_pages} more scrapes "
            f"(about {args.max_pages + 2} Firecrawl credits).",
            file=sys.stderr,
        )

    writer = BrandWriter(output)
    try:
        payload, meta = client.post(SCRAPE_ENDPOINT, scrape_body(url))
        data = payload.get("data") or {}
        if not isinstance(data, dict) or not (data.get("markdown") or data.get("metadata")):
            raise FirecrawlError("empty_response", "Firecrawl returned no markdown or metadata")
        branding = data.get("branding") or {}
        metadata = data.get("metadata") or {}
        markdown = data.get("markdown") or ""
        fetched_at = meta.get("recorded_at") or lpf_paths.utc_now()
        method = "firecrawl"
        notes: list[str] = []

        writer.add_corpus(url, markdown, fetched_at, method)
        deep_pages = []
        if args.deep:
            map_payload, _ = client.post(MAP_ENDPOINT, map_body(origin_of(url)))
            for page_url in pick_deep_urls(map_payload, url, args.max_pages):
                page_payload, page_meta = client.post(SCRAPE_ENDPOINT, scrape_body(page_url, main=False))
                page_md = (page_payload.get("data") or {}).get("markdown") or ""
                if page_md.strip():
                    writer.add_corpus(page_url, page_md, page_meta.get("recorded_at") or fetched_at, method)
                    deep_pages.append(page_url)

        name = brand_name(branding, metadata, url)
        extract = base_extract(brand=name, url=url, method=method, confidence="medium", fetched_at=fetched_at)
        extract["title"] = str(metadata.get("title") or metadata.get("ogTitle") or "")
        extract["meta_description"] = str(metadata.get("description") or metadata.get("ogDescription") or "")
        extract["hero_language"] = {"headline": first_heading(markdown)}
        extract["links"] = normalize_links(data.get("links"))
        logo_remote = branding.get("logo") or (branding.get("images") or {}).get("logo")
        extract["logo_url"] = logo_remote if isinstance(logo_remote, str) else None
        extract["logo_path"] = download(extract["logo_url"], writer, "logo", notes)
        # Screenshot URLs expire after 24h: keep the local copy, never the URL (B8).
        extract["screenshot_path"] = download(data.get("screenshot"), writer, "screenshot", notes)
        extract["deep_pages"] = deep_pages
        extract["notes"] = notes
        if not branding.get("brandName"):
            extract["missing_flags"].append("brandName (brand name fell back to logo alt, title or hostname)")
        extract["firecrawl"] = {"endpoint": SCRAPE_ENDPOINT, "fixture": meta.get("fixture"), "calls": len(client.calls)}
        extract["extract_id"] = writer.extract_id()
        extract["corpus_files"] = sorted(writer.entries, key=lambda e: e["file"])

        palette = {
            "source": url,
            "extract_id": extract["extract_id"],
            "method": "firecrawl-v2-branding",
            "colorScheme": branding.get("colorScheme") or "unknown",
            "logo": extract["logo_url"],
            "logo_path": extract["logo_path"],
            "colors": branding.get("colors") or {},
            "fonts": branding.get("fonts") or [],
            "typography": branding.get("typography") or {},
            "spacing": branding.get("spacing") or {},
        }
        writer.commit(extract, render_extract_md(extract), palette)
    except FirecrawlError as exc:
        writer.abort()
        return fail(exc.kind, exc.detail, exc.http_status)
    except Exception as exc:  # never leave partial output behind
        writer.abort()
        return fail("unexpected", f"{type(exc).__name__}: {exc}")

    print(json.dumps({
        "status": "completed",
        "brand": extract["brand"],
        "brand_dir": str(output),
        "extract_id": extract["extract_id"],
        "corpus_files": [e["file"] for e in extract["corpus_files"]],
        "deep_pages": deep_pages,
        "calls": len(client.calls),
    }, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True)
    parser.add_argument("--output", help="Brand directory (default: workspace/brands/<slug>)")
    parser.add_argument("--deep", action="store_true")
    parser.add_argument("--max-pages", type=int, default=4)
    parser.add_argument("--fixture-dir", help="Replay responses from recorded fixtures")
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
