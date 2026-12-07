#!/usr/bin/env python3
"""Basic brand extractor: stdlib fetch + html.parser. A flagged downgrade from Firecrawl.

  python3 basic_extract.py --url https://example.com [--output DIR] [--deep --max-pages 4]
  python3 basic_extract.py --html-file page.html --url https://example.com   # offline fixture

Writes the same canonical artifacts as firecrawl_extract.py (extract.json,
extract.md, palette.json, corpus/) with method "basic" and confidence "low".
No GNU grep, no jq: it runs on stock macOS.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

from extract_common import BrandWriter, base_extract, clean_brand_name, fail, lpf_paths, netguard, render_extract_md  # noqa: E402

BLOCK_TAGS = {"p", "div", "section", "article", "header", "footer", "main", "li", "ul", "ol", "br", "tr", "table",
              "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "figcaption", "nav", "aside", "form", "dd", "dt"}
SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "head"}
DEEP_PATTERN = re.compile(r"pricing|review|testimonial|faq|about|product", re.I)
HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
FONT_RE = re.compile(r"font-family\s*:\s*([^;}{]+)", re.I)


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.lines: list[str] = []
        self.buf: list[str] = []
        self.title = ""
        self.in_title = False
        self.in_svg = 0
        self.meta: dict[str, str] = {}
        self.links: list[dict] = []
        self.current_link: dict | None = None
        self.heading: str | None = None
        self.headings: list[tuple[str, str]] = []
        self.styles: list[str] = []
        self.in_style = False

    def flush(self):
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if text:
            prefix = {"h1": "# ", "h2": "## ", "h3": "### "}.get(self.heading or "", "")
            self.lines.append(prefix + text)
        self.buf = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "title" and not self.title and not self.in_svg:
            # Only the document title; inline <svg><title> elements are icon labels.
            self.in_title = True
        if tag == "svg":
            self.in_svg += 1
        if tag == "style":
            self.in_style = True
        if tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key and a.get("content"):
                self.meta[key] = a["content"]
        if a.get("style"):
            self.styles.append(a["style"])
        if tag in SKIP_TAGS:
            self.skip += 1
            return
        if tag in BLOCK_TAGS:
            self.flush()
        if tag in ("h1", "h2", "h3"):
            self.heading = tag
        if tag == "a" and a.get("href"):
            self.current_link = {"url": a["href"], "text": ""}
        if tag == "img" and a.get("alt") and not self.skip:
            self.buf.append(f" {a['alt']} ")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag == "svg" and self.in_svg:
            self.in_svg -= 1
        if tag == "style":
            self.in_style = False
        if tag in SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
            return
        if tag in ("h1", "h2", "h3"):
            text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            if text:
                self.headings.append((tag, text))
            self.flush()
            self.heading = None
        elif tag in BLOCK_TAGS:
            self.flush()
        if tag == "a" and self.current_link is not None:
            self.current_link["text"] = re.sub(r"\s+", " ", self.current_link["text"]).strip()
            self.links.append(self.current_link)
            self.current_link = None

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.in_style:
            self.styles.append(data)
        if self.skip:
            return
        self.buf.append(data)
        if self.current_link is not None:
            self.current_link["text"] += data

    def close(self):
        super().close()
        self.flush()


def parse(html_text: str) -> PageParser:
    parser = PageParser()
    parser.feed(html_text)
    parser.close()
    return parser


def fetch(url: str) -> str:
    status, headers, data = netguard.request("GET", url, headers={"Accept": "text/html"}, timeout=30, max_bytes=8 * 1024 * 1024)
    charset = "utf-8"
    m = re.search(r"charset=([\w-]+)", headers.get("content-type", ""))
    if m:
        charset = m.group(1)
    return data.decode(charset, errors="replace")


def palette_from(parser: PageParser, url: str, extract_id: str) -> dict:
    css = "\n".join(parser.styles)
    colors = Counter(c.lower() for c in HEX_RE.findall(css))
    ordered = [c for c, _ in colors.most_common(8)]
    fonts = []
    for match in FONT_RE.findall(css):
        family = match.split(",")[0].strip().strip("'\"")
        if family and family.lower() not in ("inherit", "initial") and family not in [f["family"] for f in fonts]:
            fonts.append({"family": family, "role": "body" if not fonts else "heading"})
    palette_colors = {}
    theme = parser.meta.get("theme-color")
    if theme and HEX_RE.fullmatch(theme.strip()):
        palette_colors["primary"] = theme.strip().lower()
    elif ordered:
        palette_colors["primary"] = ordered[0]
    return {
        "source": url,
        "extract_id": extract_id,
        "method": "basic-html",
        "confidence": "low",
        "colorScheme": "unknown",
        "colors": palette_colors,
        "observed_colors": ordered,
        "fonts": fonts[:4],
    }


def page_markdown(parser: PageParser) -> str:
    lines = []
    for line in parser.lines:
        if not lines or lines[-1] != line:
            lines.append(line)
    return "\n\n".join(lines)


def run(args: argparse.Namespace) -> int:
    url = args.url.strip()
    if urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
        return fail("bad_url", f"not an http(s) URL: {url!r}")
    output = Path(args.output).resolve() if args.output else lpf_paths.brand_dir(lpf_paths.brand_slug_from_url(url))
    writer = BrandWriter(output)
    try:
        if args.html_file:
            html_text = Path(args.html_file).read_text(encoding="utf-8", errors="replace")
            fetched_at = args.fetched_at or "fixture"
        else:
            html_text = fetch(url)
            fetched_at = lpf_paths.utc_now()
        parser = parse(html_text)
        markdown = page_markdown(parser)
        if not markdown.strip():
            raise ValueError("no visible text found on the page")
        writer.add_corpus(url, markdown, fetched_at, "basic")

        deep_pages = []
        if args.deep and not args.html_file:
            host = urlparse(url).netloc
            candidates = []
            for link in parser.links:
                full = urljoin(url, link["url"]).split("#")[0]
                if urlparse(full).netloc == host and DEEP_PATTERN.search(urlparse(full).path) and full not in candidates and full.rstrip("/") != url.rstrip("/"):
                    candidates.append(full)
            for page_url in candidates[: args.max_pages]:
                try:
                    sub = parse(fetch(page_url))
                except netguard.HttpError:
                    continue
                text = page_markdown(sub)
                if text.strip():
                    writer.add_corpus(page_url, text, fetched_at, "basic")
                    deep_pages.append(page_url)

        title = parser.title.strip()
        brand = clean_brand_name(parser.meta.get("og:site_name") or title) or lpf_paths.hostname(url).split(".")[0]
        extract = base_extract(brand=brand, url=url, method="basic", confidence="low", fetched_at=fetched_at)
        extract["title"] = title
        extract["meta_description"] = parser.meta.get("description") or parser.meta.get("og:description") or ""
        h1 = next((t for tag, t in parser.headings if tag == "h1"), "")
        extract["hero_language"] = {"headline": h1}
        extract["links"] = [
            {"url": urljoin(url, l["url"]), "text": l["text"]} for l in parser.links if l["text"]
        ][:200]
        extract["deep_pages"] = deep_pages
        extract["missing_flags"].append("basic extraction: no rendered JS, no branding data, low confidence")
        extract["extract_id"] = writer.extract_id()
        extract["corpus_files"] = sorted(writer.entries, key=lambda e: e["file"])
        writer.commit(extract, render_extract_md(extract), palette_from(parser, url, extract["extract_id"]))
    except netguard.OfflineError as exc:
        writer.abort()
        return fail("offline", str(exc))
    except netguard.HttpError as exc:
        writer.abort()
        return fail(exc.kind, netguard.error_detail(exc), exc.status)
    except Exception as exc:
        writer.abort()
        return fail("unexpected", f"{type(exc).__name__}: {exc}")

    print(json.dumps({
        "status": "completed",
        "method": "basic",
        "brand": extract["brand"],
        "brand_dir": str(output),
        "extract_id": extract["extract_id"],
        "corpus_files": [e["file"] for e in extract["corpus_files"]],
    }, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True, help="Source URL (also the corpus label with --html-file)")
    parser.add_argument("--output", help="Brand directory (default: workspace/brands/<slug>)")
    parser.add_argument("--html-file", help="Parse this saved HTML file instead of fetching")
    parser.add_argument("--fetched-at", help="Timestamp to record with --html-file (default: 'fixture')")
    parser.add_argument("--deep", action="store_true")
    parser.add_argument("--max-pages", type=int, default=4)
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
