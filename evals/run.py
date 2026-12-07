#!/usr/bin/env python3
"""Offline eval suite for Landing Page Factory.

  LPF_OFFLINE=1 python3 evals/run.py [-k substring] [-v]

No API keys, no network. A mock HTTP server on 127.0.0.1 stands in for
Firecrawl, OpenAI, Gemini and Bloom. Every subprocess runs with LPF_OFFLINE=1
(netguard refuses any non-localhost host and logs the attempt) and with
HTTP(S)_PROXY pointed at a dead local port, so anything that bypasses netguard
fails too. The run fails if the offline log is non-empty.

Exit 0 when every case passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html as html_mod
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zlib
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "evals" / "fixtures"
PY = sys.executable
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
sys.path.insert(0, str(ROOT / "skills" / "site-extract" / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "page-visuals" / "scripts" / "providers"))

import lpf_paths  # noqa: E402
import verdict as verdict_lib  # noqa: E402
from mock import png as mock_png  # noqa: E402

SITE = json.loads((FIX / "mock" / "firecrawl-site.json").read_text(encoding="utf-8"))
PNG = mock_png(4, 4, (10, 20, 30), (200, 100, 50))


# --------------------------------------------------------------------------- mock server

class Mock:
    """Routes for Firecrawl v2, OpenAI images, Gemini interactions, Bloom and a logo."""

    def __init__(self):
        self.requests: list[dict] = []
        self.lock = threading.Lock()
        handler = self._handler()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.handle_error = lambda *a: None  # timeouts close sockets mid-reply; not an error here
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def count(self, path_prefix: str) -> int:
        with self.lock:
            return sum(1 for r in self.requests if r["path"].startswith(path_prefix))

    def reset(self):
        with self.lock:
            self.requests.clear()

    def _handler(self):
        mock = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, body, ctype="application/json"):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the client gave up (timeout case)

            def do_GET(self):
                with mock.lock:
                    mock.requests.append({"method": "GET", "path": self.path, "body": None})
                if self.path.startswith("/logo.png") or self.path.startswith("/img/"):
                    return self._send(200, PNG, "image/png")
                if self.path.startswith("/html-image"):
                    return self._send(200, b"<html>not an image</html>", "text/html")
                return self._send(404, {"error": "not found"})

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                try:
                    body = json.loads(raw) if raw[:1] in (b"{", b"[") else None
                except json.JSONDecodeError:
                    body = None
                with mock.lock:
                    mock.requests.append({"method": "POST", "path": self.path, "body": body, "raw": raw[:2000],
                                          "headers": dict(self.headers)})
                p = self.path
                if p.startswith("/v2/scrape"):
                    return self.scrape(body or {})
                if p.startswith("/v2/map"):
                    return self._send(200, {"success": True, "links": [{"url": u} for u in SITE["map"]]})
                if p.startswith("/v1/images/"):
                    return self.openai(p, body, raw)
                if p.startswith("/v1beta/interactions"):
                    return self._send(200, {"steps": [{"type": "model_output", "content": [
                        {"type": "image", "mime_type": "image/png", "data": base64.b64encode(PNG).decode()}]}]})
                return self._send(404, {"error": "no route"})

            def scrape(self, body):
                url = str(body.get("url") or "")
                host = urlparse(url).hostname or ""
                if host == "fc-401.test":
                    return self._send(401, {"success": False, "error": "Unauthorized: invalid token"})
                if host == "fc-502.test":
                    return self._send(502, b"<html><body>Bad gateway</body></html>", "text/html")
                if host == "fc-slow.test":
                    time.sleep(3)
                    return self._send(200, {"success": True, "data": {}})
                path = urlparse(url).path or "/"
                md = SITE["pages"].get(path) or SITE["pages"].get(path.rstrip("/") or "/")
                if md is None:
                    return self._send(200, {"success": True, "data": {"markdown": "", "metadata": {"statusCode": 404}}})
                branding = json.loads(json.dumps(SITE["branding"]))
                branding["images"]["logo"] = mock.base + "/logo.png"
                data = {"markdown": md, "links": ["https://fixture-saas.test/signup"],
                        "metadata": {"title": "Fixture SaaS | Reports in minutes", "sourceURL": url, "statusCode": 200}}
                if "branding" in (body.get("formats") or []):
                    data["branding"] = branding
                    data["screenshot"] = mock.base + "/img/shot.png"
                return self._send(200, {"success": True, "data": data})

            def openai(self, path, body, raw):
                prompt = (body or {}).get("prompt") or raw.decode("latin-1")
                if "MOCK_HTML_ERROR" in prompt:
                    return self._send(200, b"<!doctype html><title>error</title>", "text/html")
                if "MOCK_NOT_IMAGE" in prompt:
                    fake = base64.b64encode(b"<!doctype html><p>nope</p>").decode()
                    return self._send(200, {"data": [{"b64_json": fake}]})
                if "MOCK_500" in prompt:
                    return self._send(500, {"error": {"message": "server error"}})
                return self._send(200, {"data": [{"b64_json": base64.b64encode(PNG).decode()}], "usage": {"total_tokens": 1}})

        return H


# --------------------------------------------------------------------------- harness

class Ctx:
    def __init__(self, mock: Mock, tmp: Path, verbose: bool):
        self.mock = mock
        self.tmp = tmp
        self.verbose = verbose
        self.offline_log = tmp / "offline.log"
        self.offline_log.write_text("")
        self.checks = 0

    def env(self, **extra) -> dict:
        env = {k: v for k, v in os.environ.items()
               if not k.endswith("_API_KEY") and not k.startswith(("LPF_", "IMAGE_", "BLOOM_", "NANO_"))
               and k not in ("SOURCE_DATE_EPOCH",)}
        env.update({
            "LPF_OFFLINE": "1",
            "LPF_OFFLINE_LOG": str(self.offline_log),
            "LPF_ENV_FILE": str(self.tmp / "no.env"),
            "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9",
            "http_proxy": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9",
            "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
            "LPF_FIRECRAWL_API_BASE": self.mock.base,
            "LPF_OPENAI_API_BASE": self.mock.base,
            "LPF_GEMINI_API_BASE": self.mock.base,
            "LPF_BLOOM_API_BASE": self.mock.base + "/bloom",
            "LPF_WORKSPACE": str(self.tmp / "workspace"),
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        env.update({k: str(v) for k, v in extra.items() if v is not None})
        for k, v in extra.items():
            if v is None:
                env.pop(k, None)
        return env

    def run(self, args: list, env: dict | None = None, cwd: Path | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
        cmd = [str(a) for a in args]
        if cmd[0].endswith(".py"):
            cmd = [PY] + cmd
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env or self.env(), cwd=str(cwd or ROOT),
                              timeout=timeout)
        if self.verbose:
            print(f"    $ {' '.join(cmd)[:160]} -> {proc.returncode}")
        return proc

    def check(self, cond, msg: str):
        self.checks += 1
        if not cond:
            raise AssertionError(msg)

    def tmpdir(self, name: str) -> Path:
        d = Path(tempfile.mkdtemp(prefix=name + "-", dir=self.tmp))
        return d

    def page_copy(self, src: str = "needs-review") -> Path:
        d = self.tmpdir("page") / src
        shutil.copytree(FIX / "pages" / src, d)
        return d


CASES: list[tuple[str, callable]] = []


def case(name):
    def wrap(fn):
        CASES.append((name, fn))
        return fn
    return wrap


def last_json(text: str):
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        return json.loads(text[start:]) if start >= 0 else None


def build(ctx: Ctx, page: Path, *extra) -> subprocess.CompletedProcess:
    return ctx.run([ROOT / "skills/page-build/scripts/build-page.py", "--page-dir", page, "--build-date", "2026-12-07", *extra])


def guard(ctx: Ctx, page: Path) -> dict:
    out = page.parent / "guard.json"
    ctx.run([ROOT / "scripts/proof-guard.py", "--page-dir", page, "--json", out, "--checked-at", "2026-12-07", "--quiet"])
    return json.loads(out.read_text())


def rules(report: dict) -> set[str]:
    return {f["rule"] for f in report["findings"] if f["severity"] == "error"}


# --------------------------------------------------------------------------- 1-4 extraction

@case("01 firecrawl replay: quote in URL survives, brandName used, corpus written, offer empty")
def c01(ctx: Ctx):
    out = ctx.tmpdir("fc") / "brand"
    url = "https://fixture-saas.test/?utm_campaign=o'brien&ref=\"spring\""
    proc = ctx.run([ROOT / "skills/site-extract/scripts/firecrawl_extract.py", "--url", url, "--output", out,
                    "--fixture-dir", FIX / "firecrawl"], env=ctx.env(LPF_FIRECRAWL_API_BASE=None))
    ctx.check(proc.returncode == 0, f"exit {proc.returncode}: {proc.stdout}{proc.stderr}")
    ex = json.loads((out / "extract.json").read_text())
    ctx.check(ex["source"] == url, f"source URL mangled: {ex['source']!r}")
    ctx.check(ex["brand"] == "Fixture SaaS", f"brand {ex['brand']!r}")
    ctx.check(ex["offer"] == "" and "offer" in ex["missing_flags"], "offer must stay empty and flagged")
    idx = json.loads((out / "corpus" / "index.json").read_text())
    ctx.check(len(idx["entries"]) == 1 and idx["entries"][0]["url"] == url, "corpus index entry")
    corpus = (out / "corpus" / idx["entries"][0]["file"]).read_text()
    ctx.check("Used by 1,200 agencies" in corpus, "corpus text written")
    ctx.check(ex["extract_id"] and json.loads((out / "palette.json").read_text())["extract_id"] == ex["extract_id"],
              "extract_id stamped in palette")
    ctx.check(ex["logo_path"] is None, "remote logo must not download offline")


@case("01b firecrawl via mock API: logo downloaded, screenshot stored locally")
def c01b(ctx: Ctx):
    out = ctx.tmpdir("fc") / "brand"
    proc = ctx.run([ROOT / "skills/site-extract/scripts/firecrawl_extract.py", "--url", "https://fixture-saas.test/",
                    "--output", out], env=ctx.env(FIRECRAWL_API_KEY="fc-test"))
    ctx.check(proc.returncode == 0, proc.stdout + proc.stderr)
    ex = json.loads((out / "extract.json").read_text())
    ctx.check(ex["logo_path"] == "logo.png" and (out / "logo.png").exists(), "logo saved")
    ctx.check(ex["screenshot_path"] and (out / ex["screenshot_path"]).exists(), "screenshot saved locally")
    ctx.check("screenshot" not in json.dumps(ex.get("links")), "no expiring screenshot URL kept")


@case("02 firecrawl errors: 401, non-JSON 502 and timeout exit non-zero with JSON error, no extract")
def c02(ctx: Ctx):
    for host, kind in (("fc-401.test", "api_error"), ("fc-502.test", "api_error"), ("fc-slow.test", "timeout")):
        out = ctx.tmpdir("fcerr") / "brand"
        proc = ctx.run([ROOT / "skills/site-extract/scripts/firecrawl_extract.py", "--url", f"https://{host}/",
                        "--output", out], env=ctx.env(FIRECRAWL_API_KEY="fc-test", LPF_HTTP_TIMEOUT="1"))
        ctx.check(proc.returncode != 0, f"{host}: expected failure")
        err = last_json(proc.stdout)
        ctx.check(err and err.get("status") == "failed" and err["error"]["kind"] in (kind, "invalid_json"),
                  f"{host}: JSON error, got {proc.stdout!r}")
        ctx.check(not (out / "extract.json").exists(), f"{host}: no partial extract")
    err401 = last_json(ctx.run([ROOT / "skills/site-extract/scripts/firecrawl_extract.py", "--url", "https://fc-401.test/",
                                "--output", ctx.tmpdir("x") / "b"], env=ctx.env(FIRECRAWL_API_KEY="fc-test")).stdout)
    ctx.check(err401["error"].get("http_status") == 401, "401 status recorded")


@case("03 --deep calls /v2/map once and scrapes no more than --max-pages")
def c03(ctx: Ctx):
    maps0, scrapes0 = ctx.mock.count("/v2/map"), ctx.mock.count("/v2/scrape")
    out = ctx.tmpdir("deep") / "brand"
    proc = ctx.run([ROOT / "skills/site-extract/scripts/firecrawl_extract.py", "--url", "https://fixture-saas.test/",
                    "--output", out, "--deep", "--max-pages", "2"], env=ctx.env(FIRECRAWL_API_KEY="fc-test"))
    ctx.check(proc.returncode == 0, proc.stdout + proc.stderr)
    maps, scrapes = ctx.mock.count("/v2/map") - maps0, ctx.mock.count("/v2/scrape") - scrapes0
    ctx.check(maps == 1, f"map calls {maps}")
    ctx.check(scrapes <= 3, f"scrapes {scrapes} > 1 + max-pages")
    ctx.check("credits" in proc.stderr, "credit estimate printed")
    ex = json.loads((out / "extract.json").read_text())
    ctx.check(1 <= len(ex["deep_pages"]) <= 2, f"deep pages {ex['deep_pages']}")


@case("04 basic extractor on an HTML fixture")
def c04(ctx: Ctx):
    out = ctx.tmpdir("basic") / "brand"
    proc = ctx.run([ROOT / "skills/site-extract/scripts/basic_extract.py", "--url", "https://basic.test/",
                    "--html-file", FIX / "html" / "basic-site.html", "--fetched-at", "2026-12-07", "--output", out])
    ctx.check(proc.returncode == 0, proc.stdout + proc.stderr)
    ex = json.loads((out / "extract.json").read_text())
    ctx.check(ex["brand"] == "Basic Fixture Co.", f"brand {ex['brand']!r}")
    ctx.check(ex["title"] == "Basic Fixture Co. | Handmade mugs", f"title {ex['title']!r} (svg title must not leak)")
    ctx.check(ex["confidence"] == "low" and ex["method"] == "basic", "low confidence basic")
    corpus = "".join(p.read_text() for p in (out / "corpus").glob("*.md"))
    ctx.check("350 ml" in corpus and "should not appear" not in corpus, "visible text only")
    pal = json.loads((out / "palette.json").read_text())
    ctx.check(pal["colors"].get("primary") == "#2f4858", f"theme-color palette {pal['colors']}")


# --------------------------------------------------------------------------- 5 images

def provider(ctx: Ctx, page: Path, shot: str, *extra, env=None) -> tuple[int, dict]:
    proc = ctx.run([ROOT / "skills/page-visuals/scripts/image_provider.py", "--page-dir", page, "--shot-id", shot,
                    *extra], env=env)
    try:
        return proc.returncode, json.loads(proc.stdout)
    except json.JSONDecodeError:
        return proc.returncode, {"raw": proc.stdout + proc.stderr}


def manifest_shot(page: Path, shot: str) -> dict:
    m = json.loads((page / "visuals" / "manifest.json").read_text())
    return next(s for s in m["shots"] if s["shot_id"] == shot)


@case("05 image provider: tiers, reference rule, fallback, path safety, no HTML saved as image")
def c05(ctx: Ctx):
    page = ctx.tmpdir("img") / "p"
    keys = ctx.env(OPENAI_API_KEY="sk-test", GEMINI_API_KEY="g-test")
    base = ["--preservation-class", "branded_environment", "--aspect-ratio", "4:5"]
    code, out = provider(ctx, page, "std", "--prompt", "ok", *base, env=keys)
    ctx.check(code == 0 and manifest_shot(page, "std")["model"] == "gpt-image-2.6-flare", f"default flare: {out}")
    s = manifest_shot(page, "std")
    ctx.check(s["model_tier"] == "standard" and s["quality"] == "high" and len(s["image_sha256"]) == 64, "manifest fields")
    req = [r for r in ctx.mock.requests if r["path"] == "/v1/images/generations"][-1]["body"]
    ctx.check(req["size"] == "1024x1280", f"4:5 size {req['size']}")
    code, _ = provider(ctx, page, "prem", "--prompt", "ok", "--tier", "premium", *base, env=keys)
    ctx.check(code == 0 and manifest_shot(page, "prem")["model"] == "gpt-image-2.6-sunburst", "premium sunburst")
    code, _ = provider(ctx, page, "envtier", "--prompt", "ok", *base, env=ctx.env(OPENAI_API_KEY="sk-test", IMAGE_TIER="premium"))
    ctx.check(manifest_shot(page, "envtier")["model"] == "gpt-image-2.6-sunburst", "IMAGE_TIER=premium")
    code, out = provider(ctx, page, "prod", "--prompt", "ok", "--preservation-class", "exact_product", env=keys)
    ctx.check(code == 2, f"exact_product without ref exits 2, got {code}")
    ref = page / "ref.png"
    ref.write_bytes(PNG)
    code, _ = provider(ctx, page, "prod", "--prompt", "ok", "--preservation-class", "exact_product", "--ref", ref, env=keys)
    edit = [r for r in ctx.mock.requests if r["path"] == "/v1/images/edits"]
    ctx.check(code == 0 and edit and b'name="image[]"' in edit[-1]["raw"], "ref goes to /v1/images/edits with image[]")
    # non-JSON primary output -> failed, gemini fallback runs
    code, out = provider(ctx, page, "fb", "--prompt", "x", *base,
                         env=ctx.env(IMAGE_PROVIDER="command", IMAGE_PROVIDER_COMMAND="echo not-json; echo warn >&2",
                                     GEMINI_API_KEY="g-test"))
    s = manifest_shot(page, "fb")
    ctx.check(code == 0 and s["provider"] == "gemini" and s["fallback"]["attempted"], f"fallback attempted: {s}")
    ctx.check("non-JSON" in s["fallback"]["primary_reason"], "primary non-JSON reason kept")
    ctx.check(s["model"] == "gemini-3.1-flash-image", "gemini standard model")
    # no fallback without its key
    code, out = provider(ctx, page, "nokey", "--prompt", "MOCK_500", *base, env=ctx.env(OPENAI_API_KEY="sk-test"))
    s = manifest_shot(page, "nokey")
    ctx.check(code == 10 and s["status"] == "failed" and not s["fallback"]["attempted"], "no keyless fallback")
    # traversal
    code, out = provider(ctx, page, "../evil", "--prompt", "x", *base, env=keys)
    ctx.check(code == 1 and not (page.parent / "evil.png").exists(), "traversal shot_id rejected")
    proc = ctx.run([ROOT / "skills/page-visuals/scripts/image_provider.py", "--page-name", "../x", "--shot-id", "a",
                    "--prompt", "x", *base])
    ctx.check(proc.returncode == 1, "traversal page_name rejected")
    # HTML bodies never saved
    for marker in ("MOCK_HTML_ERROR", "MOCK_NOT_IMAGE"):
        sid = marker.lower().replace("_", "-")
        code, _ = provider(ctx, page, sid, "--prompt", marker, *base, "--fallback-provider", "none",
                           env=ctx.env(OPENAI_API_KEY="sk-test"))
        ctx.check(code == 10 and not list((page / "visuals").glob(sid + ".*")), f"{marker}: nothing saved")
    # extension from magic bytes
    ctx.check((page / "visuals" / "std.png").exists(), "PNG bytes saved as .png")
    # dry-run mock is deterministic
    a = provider(ctx, page, "m1", "--prompt", "same", *base, "--dry-run")[0]
    b = provider(ctx, page, "m2", "--prompt", "same", *base, "--dry-run")[0]
    ctx.check(a == 0 and b == 0 and manifest_shot(page, "m1")["image_sha256"] == manifest_shot(page, "m2")["image_sha256"],
              "mock deterministic")
    help_text = ctx.run([ROOT / "skills/page-visuals/scripts/image_provider.py", "--help"]).stdout
    for model in ("gpt-image-2.6-flare", "gpt-image-2.6-sunburst", "gemini-3.1-flash-image", "gemini-3-pro-image"):
        ctx.check(model in help_text, f"--help lists {model}")


# --------------------------------------------------------------------------- 6 builder

class Html(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags: list[tuple[str, dict]] = []
        self.sections: list[dict] = []
        self._section = None
        self.text: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if tag in ("style", "script"):
            self._skip += 1
        if tag == "section":
            self._section = {"attrs": a, "text": ""}
            self.sections.append(self._section)

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.text.append(data)
            if self._section is not None:
                self._section["text"] += data


@case("06 builder output: structure, accessibility, no internal strings or absolute paths")
def c06(ctx: Ctx):
    page = ctx.page_copy("needs-review")
    proc = build(ctx, page)
    ctx.check(proc.returncode == 0, proc.stdout + proc.stderr)
    html = (page / "index.html").read_text()
    p = Html()
    p.feed(html)
    tags = [t for t, _ in p.tags]
    ctx.check(tags.count("h1") == 1, "exactly one h1")
    ctx.check(re.search(r'<html lang="en-GB"', html), "lang from locale")
    for t in ("header", "main", "footer"):
        ctx.check(t in tags, f"<{t}> present")
    ctx.check(":focus-visible" in html, "focus-visible style")
    imgs = [a for t, a in p.tags if t == "img"]
    ctx.check(imgs and all(a.get("alt") and a.get("width") and a.get("height") for a in imgs), "img alt/width/height")
    ids = {a.get("id") for _, a in p.tags if a.get("id")}
    anchors = [a["href"][1:] for t, a in p.tags if t == "a" and a.get("href", "").startswith("#")]
    ctx.check(all(x in ids for x in anchors), f"dead anchors: {[x for x in anchors if x not in ids]}")
    ctx.check(all(s["text"].strip() for s in p.sections), "no empty sections")
    for bad in ("Current review flags", "Use the named proof", "Add branded-environment", "[proof:", "review flag",
                str(ROOT), "/tmp/", "/home/", "/Users/"):
        ctx.check(bad not in html, f"internal string or path in page: {bad!r}")
    auto = json.loads((page / "qa-auto.json").read_text())
    failed = [c for c in auto["build_checks"] if not c["pass"]]
    ctx.check(not failed, f"build checks failed: {failed}")
    ctx.check(sum("contrast" in c["check"] for c in auto["build_checks"]) >= 3, "AA contrast checked (text, muted, button)")
    concept = [a for t, a in p.tags if t == "img" and a.get("data-preservation-class") == "concept_support"]
    ctx.check(concept and all(a.get("data-illustrative") == "true" for a in concept), "concept images marked")
    ctx.check("Illustration" in "".join(p.text), "illustration caption")


# --------------------------------------------------------------------------- 7-8 proof guard

def mutate(ctx: Ctx, fn) -> Path:
    page = ctx.page_copy("needs-review")
    strategy = json.loads((page / "strategy.json").read_text())
    copy = (page / "copy.md").read_text()
    out = fn(page, strategy, copy)
    if out:
        strategy, copy = out
    (page / "strategy.json").write_text(json.dumps(strategy, indent=2))
    (page / "copy.md").write_text(copy)
    build(ctx, page)
    return page


@case("07 proof guard negatives")
def c07(ctx: Ctx):
    proc = ctx.run([ROOT / "scripts/proof-guard.py", "--page-dir", FIX / "pages" / "invented-stat"])
    msg = proc.stdout + proc.stderr
    ctx.check(proc.returncode == 1 and "number_untraced" in msg and "50,000+" in msg, "A4: 50,000+")

    def add_para(text):
        return lambda page, s, c: (s, c.replace("### Heading\nWhat buyers say\n", f"### Heading\nWhat buyers say\n{text}\n"))

    page = mutate(ctx, add_para("Two million cups brewed."))
    ctx.check("number_untraced" in rules(guard(ctx, page)), "spelled-out 'Two million'")

    def fake_quote(page, s, c):
        s["proof_inventory"].append({"id": "q2", "class": "testimonial", "provenance": "verified_source",
                                     "exact_quote": "Best purchase I have made all year.", "attribution": "Alex P.",
                                     "source_ref": {"corpus_file": "kettle01.md", "snippet": "Best purchase I have made all year."},
                                     "shippable": True})
        return s, c
    r = rules(guard(ctx, mutate(ctx, fake_quote)))
    ctx.check("quote_untraced" in r and "verified_untraced" in r, f"invented testimonial: {r}")

    def brief_verified(page, s, c):
        (page / "brand" / "corpus" / "brief.md").write_text("Operator says: Loved by chefs.\n")
        s["proof_inventory"].append({"id": "b1", "class": "other", "provenance": "verified_source", "text": "Loved by chefs",
                                     "source_ref": {"corpus_file": "brief.md", "snippet": "Loved by chefs"}, "shippable": True})
        return s, c
    ctx.check("verified_on_manual_brief" in rules(guard(ctx, mutate(ctx, brief_verified))), "manual brief can't verify")

    page = mutate(ctx, add_para("Loved by 50,000+ tea drinkers"))
    r = rules(guard(ctx, page))
    ctx.check("nonshippable_leak" in r, f"placeholder leak: {r}")
    page = mutate(ctx, add_para("Best kettle in the world."))
    ctx.check("forbidden_claim" in rules(guard(ctx, page)), "forbidden claim")

    def screenshot_alt(page, s, c):
        m = json.loads((page / "visuals" / "manifest.json").read_text())
        for shot in m["shots"]:
            if shot["preservation_class"] == "concept_support":
                shot["alt"] = "Screenshot of the real app dashboard"
        (page / "visuals" / "manifest.json").write_text(json.dumps(m))
    ctx.check("concept_alt_claims_real_ui" in rules(guard(ctx, mutate(ctx, screenshot_alt))), "concept image with screenshot alt")

    def rival(page, s, c):
        (page / "inputs").mkdir(exist_ok=True)
        (page / "inputs" / "stealads-angles.json").write_text(json.dumps({"source": "stealads", "retrieved_at": "2026-12-07",
            "sample_note": "s", "angles": [{"hook_type": "x", "summary": "The only kettle baristas trust"}]}))
        return s, c.replace("A concealed element heats the water directly.",
                            "A concealed element heats the water directly. The only kettle baristas trust.")
    ctx.check("rival_leak" in rules(guard(ctx, mutate(ctx, rival))), "rival ad text leak")


@case("08 proof guard positives, including allow entries with a reason")
def c08(ctx: Ctx):
    report = guard(ctx, ctx.page_copy("needs-review"))
    ctx.check(report["status"] == "pass", f"fixture passes: {report['findings']}")
    ctx.check(report["counts"]["numbers_checked"] > 0 and report["counts"]["quotes_checked"] == 1, "counts")

    def allowed(page, s, c):
        s["proof_guard"] = {"allow": [{"text": "24/7", "reason": "support hours from the operator's contract"}]}
        return s, c.replace("Friction reducer: Free returns within 30 days.", "Friction reducer: Free returns within 30 days. Support 24/7.")
    ctx.check(guard(ctx, mutate(ctx, allowed))["status"] == "pass", "allow entry with reason")

    def no_reason(page, s, c):
        s["proof_guard"] = {"allow": [{"text": "24/7"}]}
        return s, c.replace("Friction reducer: Free returns within 30 days.", "Friction reducer: Free returns within 30 days. Support 24/7.")
    r = rules(guard(ctx, mutate(ctx, no_reason)))
    ctx.check("allow_without_reason" in r and "number_untraced" in r, f"allow without reason rejected: {r}")

    def attested(page, s, c):
        s["proof_inventory"].append({"id": "op1", "class": "other", "provenance": "operator_supplied",
                                     "text": "Designed in Leeds", "operator_attested": True, "attested_by": "Ops lead",
                                     "attested_at": "2026-12-07", "shippable": True})
        s["features"] = s.get("features", []) + ["Designed in Leeds"]
        return s, c
    ctx.check(guard(ctx, mutate(ctx, attested))["status"] == "pass", "attested operator item")

    def sourced_testimonial(page, s, c):
        (page / "brand" / "testimonials.json").write_text(json.dumps({"testimonials": [
            {"quote": "Quiet, quick and easy to clean.", "attribution": "Jo M., Reviewer", "source_url": "https://reviews.test/k",
             "captured_at": "2026-12-07"}, {"quote": "incomplete"}]}))
        s["proof_inventory"].append({"id": "q3", "class": "testimonial", "provenance": "verified_source",
                                     "exact_quote": "Quiet, quick and easy to clean.", "attribution": "Jo M., Reviewer",
                                     "source_ref": {"url": "https://reviews.test/k", "corpus_file": "testimonials.json",
                                                    "snippet": "Quiet, quick and easy to clean."}, "shippable": True})
        return s, c
    report = guard(ctx, mutate(ctx, sourced_testimonial))
    ctx.check(report["status"] == "pass", f"sourced testimonial accepted: {report['findings']}")
    ctx.check(any(f["rule"] == "testimonial_source_incomplete" for f in report["findings"]), "incomplete entry warned")


# --------------------------------------------------------------------------- 9 verdicts

@case("09 verdict rules and pipeline exit codes")
def c09(ctx: Ctx):
    page = ctx.page_copy("needs-review")
    build(ctx, page)
    qa = (page / "qa.md").read_text()
    ctx.check(verdict_lib.read_qa_verdict(page / "qa.md") == "needs-review", "builder scaffold is needs-review")
    # agent claims shippable while a flag is open -> effective needs-review
    (page / "qa.md").write_text(re.sub(r"## Verdict\n- .*", "## Verdict\n- shippable", qa))
    ev = verdict_lib.effective_verdict(page)
    ctx.check(ev["effective"] == "needs-review" and any("unresolved" in r for r in ev["reasons"]), f"open flag blocks ship: {ev}")
    # resolve flags, then a fail dimension still blocks shippable
    meta = json.loads((page / "meta.json").read_text())
    for f in meta["review_flags"]:
        f["resolved"], f["resolved_by"] = True, "eval"
    (page / "meta.json").write_text(json.dumps(meta))
    ctx.check(verdict_lib.effective_verdict(page)["effective"] == "shippable", "all clear -> shippable")
    (page / "qa.md").write_text((page / "qa.md").read_text().replace("| copy sharpness | - | 8 | manual |", "| copy sharpness | 5 | 8 | fail |"))
    ctx.check(verdict_lib.effective_verdict(page)["effective"] == "needs-review", "fail dimension -> not shippable")
    # unresolved strategy flags survive a rebuild
    page2 = ctx.page_copy("needs-review")
    build(ctx, page2)
    build(ctx, page2, "--build-date", "2026-12-08")
    flags = json.loads((page2 / "meta.json").read_text())["review_flags"]
    ctx.check(any("keep-warm" in f["text"] and not f["resolved"] for f in flags), "flag survives rebuild")
    # builder never writes shippable
    for path in (ROOT / "skills/page-build/scripts").glob("*.py"):
        src = path.read_text()
        ctx.check('"shippable"' not in src and 'verdict = "shippable"' not in src, f"{path.name} mentions shippable")
    # pipeline exit codes: 2 paused, 0 built, 3 blocked, 1 error
    ws = ctx.tmpdir("ws")
    env = ctx.env(FIRECRAWL_API_KEY="fc-test", LPF_WORKSPACE=ws)
    pipe = ROOT / "scripts/run-pipeline.py"
    proc = ctx.run([pipe, "--url", "https://fixture-saas.test", "--page-name", "smoke", "--through", "page-qa"], env=env)
    out = last_json(proc.stdout)
    ctx.check(proc.returncode == 2 and out["next_stage"] == "page-strategy", f"A12 pause at strategy: {proc.returncode} {proc.stdout[:300]}")
    proc = ctx.run([pipe, "--page-name", "Bad Name!", "--through", "page-qa"], env=env)
    ctx.check(proc.returncode == 1, f"bad page name -> 1, got {proc.returncode}")
    page = ws / "pages" / "smoke"
    shutil.copy(FIX / "pipeline/fixture-saas/strategy.json", page / "strategy.json")
    shutil.copy(FIX / "pipeline/fixture-saas/copy.md", page / "copy.md")
    brand = ws / "brands" / "fixture-saas-test"
    ctx.check(brand.is_dir(), "brand scoped under brands/<slug>")
    proc = ctx.run([pipe, "--url", "https://fixture-saas.test", "--page-name", "smoke", "--through", "page-qa"], env=env)
    ctx.check(proc.returncode == 2 and last_json(proc.stdout)["next_stage"] == "brand-profile", "pause at brand-profile")
    eid = json.loads((brand / "extract.json").read_text())["extract_id"]
    (brand / "profile.md").write_text(f"# Profile\n\nSource extract: {eid}\n")
    proc = ctx.run([pipe, "--url", "https://fixture-saas.test", "--page-name", "smoke", "--through", "page-qa"], env=env)
    ctx.check(proc.returncode == 2 and last_json(proc.stdout)["next_stage"] == "page-visuals", "pause at visuals")
    provider(ctx, page, "hero", "--prompt", "hero", "--preservation-class", "concept_support", "--dry-run",
             "--alt", "Illustration of a report", env=env)
    proc = ctx.run([pipe, "--url", "https://fixture-saas.test", "--page-name", "smoke", "--through", "page-qa"], env=env)
    ctx.check(proc.returncode == 0 and verdict_lib.read_qa_verdict(page / "qa.md") == "needs-review",
              f"pipeline builds needs-review: {proc.returncode} {proc.stdout[-400:]}")
    (page / "copy.md").write_text((page / "copy.md").read_text().replace("No card required.", "No card required. Join 9,999 teams."))
    proc = ctx.run([pipe, "--url", "https://fixture-saas.test", "--page-name", "smoke", "--through", "page-qa",
                    "--force-build"], env=env)
    ctx.check(proc.returncode == 3, f"invented number -> blocked exit 3, got {proc.returncode}")


# --------------------------------------------------------------------------- 10 brand scoping

@case("10 brand scoping: brand B never reuses brand A's profile")
def c10(ctx: Ctx):
    ws = ctx.tmpdir("ws")
    for slug in ("brand-a", "brand-b"):
        d = ws / "brands" / slug
        d.mkdir(parents=True)
        (d / "profile.md").write_text(f"# {slug}\n")
    (ws / "brand").mkdir()
    (ws / "brand" / "profile.md").write_text("# legacy\n")
    (ws / "brand" / "extract.json").write_text("{}")
    page = ws / "pages" / "pb"
    page.mkdir(parents=True)
    code = ("import sys,json;sys.path.insert(0,sys.argv[1]);import lpf_paths;from pathlib import Path;"
            "p=Path(sys.argv[2]);print(lpf_paths.resolve_brand_dir(p,{'brand_slug':sys.argv[3]}))")
    env = ctx.env(LPF_WORKSPACE=ws)
    got_b = ctx.run([PY, "-c", code, ROOT / "scripts/lib", page, "brand-b"], env=env).stdout.strip()
    got_a = ctx.run([PY, "-c", code, ROOT / "scripts/lib", page, "brand-a"], env=env).stdout.strip()
    ctx.check(got_b.endswith("brands/brand-b") and got_a.endswith("brands/brand-a"), f"{got_a} {got_b}")
    proc = ctx.run([PY, "-c", code, ROOT / "scripts/lib", page, "brand-c"], env=env)
    ctx.check(proc.stdout.strip().endswith("/brand") and "legacy" in proc.stderr, "unknown slug -> legacy with notice")
    ctx.check(lpf_paths.brand_slug_from_url("https://shop.example.co.uk/x") != lpf_paths.brand_slug_from_url("https://other.example/"),
              "slugs differ per host")


# --------------------------------------------------------------------------- 11 examples

@case("11 examples rebuild byte for byte and pass the proof guard")
def c11(ctx: Ctx):
    proc = ctx.run([ROOT / "scripts/build-examples.py", "--check"])
    ctx.check(proc.returncode == 0, proc.stdout + proc.stderr)
    for d in sorted((ROOT / "examples").glob("*-preview")):
        p = ctx.run([ROOT / "scripts/proof-guard.py", "--page-dir", d])
        ctx.check(p.returncode == 0, f"{d.name}: {p.stdout}")
        html = (d / "index.html").read_text()
        ctx.check("demo-notice" in html, f"{d.name}: demo notice")
    bad = re.compile(r"Current review flags|Use the named proof|Add branded-environment|/tmp/|/Users/|/home/")
    for f in (ROOT / "examples").rglob("*"):
        if f.is_file() and f.suffix in (".html", ".json", ".md"):
            ctx.check(not bad.search(f.read_text(encoding="utf-8")), f"A7: {f.relative_to(ROOT)}")
    stealads_dir = ROOT / "examples/stealads-preview"
    stealads = re.sub(r"<style.*?</style>", "", (stealads_dir / "index.html").read_text(), flags=re.S)
    sourced = json.loads((stealads_dir / "brand/testimonials.json").read_text())["testimonials"]
    capture = json.loads((stealads_dir / "brand/capture.json").read_text())
    ctx.check(sourced and all(t["source_url"] == capture["url"] and t["captured_at"] == capture["fetched_at"][:10]
                              for t in sourced), "stealads example: testimonials carry the capture's URL and date")
    shown = re.findall(r"<blockquote><p>(.*?)</p></blockquote>", stealads, flags=re.S)
    quotes = {html_mod.unescape(b) for b in shown}
    ctx.check(shown and quotes <= {t["quote"] for t in sourced}, "stealads example: every rendered quote is a sourced testimonial")
    ctx.check(not re.search(r"\$\d", stealads), "stealads example: no prices")


# --------------------------------------------------------------------------- 12 StealAds

def big_png(path: Path, w=700, h=700):
    raw = b"".join(b"\x00" + os.urandom(w * 3) for _ in range(h))

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))


@case("12 StealAds handoff and intake")
def c12(ctx: Ctx):
    script = ROOT / "scripts/stealads-handoff.py"
    page = ctx.page_copy("needs-review")
    proc = ctx.run([script, "--page-dir", page])
    d = json.loads((page / "stealads/stealads-handoff.json").read_text())
    ctx.check(proc.returncode == 0 and d["status"] == "not_eligible" and d["offer"] is None and not d["assets"], "A11")
    # make it shippable: agent verdict + resolved flags
    meta = json.loads((page / "meta.json").read_text())
    for f in meta["review_flags"]:
        f["resolved"], f["resolved_by"] = True, "eval"
    (page / "meta.json").write_text(json.dumps(meta))
    (page / "qa.md").write_text(re.sub(r"## Verdict\n- .*", "## Verdict\n- shippable", (page / "qa.md").read_text()))
    big_png(page / "visuals" / "lifestyle.png")
    m = json.loads((page / "visuals/manifest.json").read_text())
    for s in m["shots"]:
        if s["shot_id"] == "lifestyle":
            s["image_sha256"] = hashlib.sha256((page / "visuals/lifestyle.png").read_bytes()).hexdigest()
    (page / "visuals/manifest.json").write_text(json.dumps(m))
    proc = ctx.run([script, "--page-dir", page, "--page-url", "https://kettle.test/lp"])
    d = json.loads((page / "stealads/stealads-handoff.json").read_text())
    ctx.check(d["status"] == "ready" and d["qa_verified"], f"ready: {d['status']} {d['reasons']}")
    ctx.check(d["offer"] is None and {c["id"] for c in d["offer_candidates"]} == {"price", "returns"}, "offer null, candidates")
    classes = {a["preservation_class"] for a in d["assets"]}
    ctx.check("concept_support" not in classes and {"exact_product", "branded_environment"} <= classes, f"assets {classes}")
    ctx.check(any(s["shot_id"] == "mechanism" for s in d["skipped"]), "concept image skipped")
    for a in d["assets"]:
        if a["upload_ready"]:
            ctx.check((page / a["upload_path"]).stat().st_size <= 512 * 1024, f"{a['asset_id']} upload > 512 KiB")
        else:
            ctx.check(a["upload_note"], "oversize asset explains itself")
        ctx.check(re.fullmatch(r"lpf-needs-review-[a-z0-9._-]+-[0-9a-f]{8}", a["idempotency_key"]), a["idempotency_key"])
    keys1 = [a["idempotency_key"] for a in d["assets"]]
    ctx.run([script, "--page-dir", page, "--page-url", "https://kettle.test/lp"])
    keys2 = [a["idempotency_key"] for a in json.loads((page / "stealads/stealads-handoff.json").read_text())["assets"]]
    ctx.check(keys1 == keys2, "stable idempotency keys")
    draft = d["campaign_handoff"]["prompt_draft"]
    ctx.check("$49" not in draft and "Free returns" not in draft, "prompt draft has no offer")
    ctx.check("pricingTier" not in d["brand_facts_suggestion"], "no pricing in brand facts")
    # --allow-draft on needs-review
    page2 = ctx.page_copy("needs-review")
    ctx.run([script, "--page-dir", page2, "--allow-draft"])
    d2 = json.loads((page2 / "stealads/stealads-handoff.json").read_text())
    ctx.check(d2["status"] == "ready" and d2["qa_verified"] is False, "allow-draft marks qa_verified false")
    # blocked page never eligible, even with --allow-draft
    ctx.run([script, "--page-dir", FIX / "pages" / "invented-stat", "--allow-draft"])
    d3 = json.loads((FIX / "pages/invented-stat/stealads/stealads-handoff.json").read_text())
    shutil.rmtree(FIX / "pages/invented-stat/stealads")
    ctx.check(d3["status"] == "not_eligible", "blocked page not eligible")
    # intake validator
    v = ROOT / "scripts/validate-stealads-intake.py"
    good = ctx.tmpdir("intake") / "angles.json"
    good.write_text(json.dumps({"source": "stealads", "retrieved_at": "2026-12-07", "sample_note": "capped",
                                "angles": [{"hook_type": "pain", "summary": "x", "run_days": 120, "provenance": "rival_ad_evidence"}]}))
    ctx.check(ctx.run([v, "--file", good]).returncode == 0, "valid intake")
    bad = good.parent / "bad.json"
    bad.write_text(json.dumps({"source": "stealads", "retrieved_at": "2026-12-07", "sample_note": "s",
                               "angles": [{"hook_type": "pain", "summary": "x", "provenance": "rival_ad_evidence", "shippable": True}]}))
    ctx.check(ctx.run([v, "--file", bad]).returncode == 1, "rival evidence marked shippable rejected")


# --------------------------------------------------------------------------- 13 secret guard

@case("13 secret guard: no rg needed, detects real keys, placeholders pass")
def c13(ctx: Ctx):
    repo = ctx.tmpdir("secrets")
    (repo / "scripts").mkdir()
    shutil.copy(ROOT / "scripts/check-secrets.py", repo / "scripts/check-secrets.py")
    shutil.copy(ROOT / "scripts/check-secrets.sh", repo / "scripts/check-secrets.sh")
    gitenv = ctx.env(GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="e", GIT_AUTHOR_EMAIL="e@e",
                     GIT_COMMITTER_NAME="e", GIT_COMMITTER_EMAIL="e@e")
    ctx.run(["git", "init", "-q", repo], env=gitenv)
    ctx.run(["git", "-C", repo, "add", "-A"], env=gitenv)
    ctx.run(["git", "-C", repo, "commit", "-qm", "init"], env=gitenv)
    bindir = ctx.tmpdir("bin")
    for tool in ("git", "bash", "sed", "dirname", "cat"):
        found = shutil.which(tool)
        if found:
            os.symlink(found, bindir / tool)
    os.symlink(PY, bindir / "python3")
    ctx.check(not (bindir / "rg").exists(), "rg absent from PATH")
    env = {**gitenv, "PATH": str(bindir)}
    proc = ctx.run(["bash", repo / "scripts/check-secrets.sh"], env=env, cwd=repo)
    ctx.check(proc.returncode == 0, f"clean repo passes: {proc.stderr}")
    planted = {
        "firecrawl": "fc-" + "0123456789abcdef" * 2,
        "openai-project": "sk-proj-" + "a1B2c3D4e5F6g7H8i9J0k1L2",
        "google": "AIza" + "SyA1234567890abcdefghijklmnopqrstuv",
        "export": "export OPENAI_API_KEY=" + "realvalue1234567",
    }
    for name, secret in planted.items():
        f = repo / "leak.txt"
        f.write_text(f"{secret}\n")
        ctx.run(["git", "-C", repo, "add", "leak.txt"], env=gitenv)
        proc = ctx.run(["bash", repo / "scripts/check-secrets.sh"], env=env, cwd=repo)
        ctx.check(proc.returncode == 1, f"{name} not detected")
        ctx.check(secret not in proc.stderr + proc.stdout, f"{name}: secret echoed")
        ctx.run(["git", "-C", repo, "rm", "-q", "--cached", "leak.txt"], env=gitenv)
        f.unlink()
    f = repo / "ok.env"
    f.write_text("OPENAI_API_KEY=your_key_here\nexport GEMINI_API_KEY=$GEMINI_API_KEY\nFIRECRAWL_API_KEY=\nBLOOM_API_KEY=<key>\n")
    ctx.run(["git", "-C", repo, "add", "ok.env"], env=gitenv)
    proc = ctx.run(["bash", repo / "scripts/check-secrets.sh"], env=env, cwd=repo)
    ctx.check(proc.returncode == 0, f"placeholders pass: {proc.stderr}")


# --------------------------------------------------------------------------- 14 install

@case("14 install: dry-run lists two targets, real install excludes workspace, reinstall keeps it")
def c14(ctx: Ctx):
    src = ctx.tmpdir("src") / "landing-page-factory"
    files = subprocess.run(["git", "-C", ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                           capture_output=True, check=True).stdout.decode().split("\0")
    for rel in filter(None, files):
        if (ROOT / rel).is_file():
            (src / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, src / rel)
    (src / "workspace" / "pages" / "mine").mkdir(parents=True)
    (src / "memory").mkdir()
    (src / ".env").write_text("OPENAI_API_KEY=" + "x" * 20 + "\n")
    target, codex = ctx.tmpdir("target"), ctx.tmpdir("codex")
    env = ctx.env(CODEX_HOME=codex, HOME=ctx.tmpdir("home"))
    proc = ctx.run(["bash", src / "install.sh", "--dry-run", "--codex", "--target", target], env=env, cwd=ctx.tmp)
    ctx.check(proc.returncode == 0 and str(target) in proc.stdout and str(codex) in proc.stdout, proc.stdout + proc.stderr)
    ctx.check(not any(target.iterdir()) and not any(codex.iterdir()), "dry-run writes nothing")
    proc = ctx.run(["bash", src / "install.sh", "--target", target], env=env, cwd=ctx.tmp)
    inst = target / "landing-page-factory"
    ctx.check(proc.returncode == 0 and (inst / "SKILL.md").exists(), proc.stdout + proc.stderr)
    for excluded in ("workspace", "memory", ".env", ".git"):
        ctx.check(not (inst / excluded).exists(), f"install includes {excluded}")
    ctx.check((inst / ".env.example").exists(), ".env.example installed")
    ws = inst / "workspace" / "pages" / "kept"
    ws.mkdir(parents=True)
    proc = ctx.run(["bash", src / "install.sh", "--target", target], env=env, cwd=ctx.tmp)
    ctx.check(proc.returncode == 0 and ws.is_dir(), "reinstall keeps an in-place $LPF_WORKSPACE")
    ctx.check(not (ctx.tmp / "workspace" / "pages" / "mine").exists(), "nothing created in cwd")


# --------------------------------------------------------------------------- 15 docs lint

DOC_FILES = ["README.md", "SETUP.md", "AGENTS.md", "CLAUDE.md", "SKILL.md"]


@case("15 docs lint: referenced paths exist, no retired-framework mentions, env vars documented")
def c15(ctx: Ctx):
    docs = [ROOT / f for f in DOC_FILES] + sorted((ROOT / "skills").glob("*/SKILL.md"))
    missing = []
    for doc in docs:
        for token in re.findall(r"`([^`\n]+)`", doc.read_text(encoding="utf-8")):
            token = token.strip().split()[0] if token.strip() else ""
            if "/" not in token or token.startswith(("http", "$", "~", "-")) or re.search(r"[<\[*{$]", token):
                continue
            if token.startswith(("workspace/", "memory/", "brands/", "pages/", "inputs/", "stealads/", "visuals/", "brand/",
                                 "corpus/")):
                continue
            if token.startswith(("/", "./workspace")) or ":" in token or "=" in token:
                continue
            clean = token.rstrip(".,:;)")
            if not ((ROOT / clean).exists() or (doc.parent / clean).exists()):
                missing.append(f"{doc.relative_to(ROOT)}: {clean}")
    ctx.check(not missing, "missing doc paths:\n      " + "\n      ".join(missing))
    hits = []
    for f in ROOT.rglob("*"):
        if ".git" in f.parts or ".tmp" in f.parts or f.name == "CHANGELOG.md" or not f.is_file() \
                or f.suffix in (".png", ".jpg"):
            continue
        try:
            if re.search("open" + "claw|clawd" + "bot", f.read_text(encoding="utf-8"), re.I):
                hits.append(str(f.relative_to(ROOT)))
        except UnicodeDecodeError:
            pass
    ctx.check(not hits, f"retired framework mentions: {hits}")
    ctx.check(not (ROOT / ("clawd" + "bot.json")).exists() and not (ROOT / "IDENTITY.md").exists(), "A2 files gone")
    example = (ROOT / ".env.example").read_text()
    used = set()
    for f in list(ROOT.glob("scripts/**/*.py")) + list(ROOT.glob("skills/**/*.py")) + list(ROOT.glob("skills/**/*.sh")) \
            + list(ROOT.glob("scripts/*.sh")) + [ROOT / "doctor.sh"]:
        text = f.read_text(encoding="utf-8")
        used |= set(re.findall(r"""(?:environ(?:\.get)?\(\s*|env\.get\(\s*|getenv\(\s*|lpf_env_value\s+|key_set\s+)["']?([A-Z][A-Z0-9_]{3,})""", text))
        used |= set(re.findall(r"\b((?:LPF|IMAGE|BLOOM)_[A-Z0-9_]+|[A-Z]+_API_KEY)\b", text))
    ignore = {"CODEX_HOME", "HOME", "PATH", "IMAGE_SIZES", "SOURCE_DATE_EPOCH_X", "LPF_TEST", "ANTHROPIC_API_KEY",
              "GOOGLE_API_KEY", "STEALADS_API_KEY", "FAL_KEY", "BASH_SOURCE"}
    undocumented = sorted(v for v in used if v not in ignore and v not in example and not v.startswith("_"))
    ctx.check(not undocumented, f"env vars missing from .env.example: {undocumented}")


# --------------------------------------------------------------------------- 16 lint

@case("16 lint: bash -n on every shell script, py_compile on every Python file")
def c16(ctx: Ctx):
    shells = [ROOT / "install.sh", ROOT / "uninstall.sh", ROOT / "doctor.sh"] + sorted(ROOT.glob("scripts/*.sh")) \
        + sorted(ROOT.glob("skills/*/scripts/*.sh")) + sorted(ROOT.glob("skills/*/scripts/providers/*.sh"))
    for sh in shells:
        p = ctx.run(["bash", "-n", sh])
        ctx.check(p.returncode == 0, f"bash -n {sh.name}: {p.stderr}")
        text = sh.read_text()
        for bad in ("declare -A", "mapfile", "readarray", "${!", "|&", ",,}", "^^}"):
            ctx.check(bad not in text, f"{sh.name}: '{bad}' is not bash 3.2")
    import py_compile
    cfile = str(ctx.tmp / "compile.pyc")
    for f in sorted(ROOT.rglob("*.py")):
        if ".git" in f.parts or "evals/.tmp" in str(f):
            continue
        try:
            py_compile.compile(str(f), cfile=cfile, doraise=True)
        except py_compile.PyCompileError as exc:
            raise AssertionError(f"py_compile {f.relative_to(ROOT)}: {exc}")
        ctx.checks += 1


# --------------------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-k", help="run only cases whose name contains this")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--keep", action="store_true", help="keep the temp directory")
    args = ap.parse_args(argv)
    os.environ["LPF_OFFLINE"] = "1"
    tmp_root = ROOT / "evals" / ".tmp"
    tmp_root.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="run-", dir=tmp_root))
    mock = Mock()
    ctx = Ctx(mock, tmp, args.verbose)
    passed = failed = 0
    started = time.time()
    print(f"Landing Page Factory evals (offline, mock at {mock.base})")
    try:
        for name, fn in CASES:
            if args.k and args.k not in name:
                continue
            t0 = time.time()
            before = ctx.checks
            try:
                fn(ctx)
                passed += 1
                print(f"  ok    {name} ({ctx.checks - before} checks, {time.time() - t0:.1f}s)")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"  FAIL  {name}\n        {exc}")
                if args.verbose:
                    traceback.print_exc()
    finally:
        mock.close()
    blocked = [l for l in ctx.offline_log.read_text().splitlines() if l.strip()]
    if blocked:
        failed += 1
        print(f"  FAIL  offline guard: {len(blocked)} non-localhost request(s) attempted: {blocked[:5]}")
    else:
        print("  ok    offline guard: 0 non-localhost requests (OfflineError count 0)")
    print(f"\n{passed} passed, {failed} failed, {ctx.checks} checks, {len(mock.requests)} mock requests, "
          f"{time.time() - started:.1f}s")
    if not args.keep:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
