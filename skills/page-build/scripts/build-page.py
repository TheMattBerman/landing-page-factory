#!/usr/bin/env python3
"""Build a landing page from strategy.json + copy.md + brand palette + visuals.

  python3 build-page.py --page-dir workspace/pages/<page> [--brand-dir DIR] [--build-date YYYY-MM-DD]
  python3 build-page.py --page-name <page>

Writes, in the page directory:
  index.html        one shared, section-driven template (sections render only with content)
  meta.json         build metadata (schema landing-page-factory/meta@2)
  proof-guard.json  result of scripts/proof-guard.py rules against the brand corpus
  qa-auto.json      automated QA checks
  qa.md             QA scaffold; verdict is `blocked` or `needs-review`, never better

Deterministic: same inputs + same --build-date give byte-identical output.
Never invents copy, CTAs or proof. Review flags go to qa.md and meta.json only.
"""

from __future__ import annotations

import argparse
import html
import re
import struct
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import lpf_paths  # noqa: E402
import proof_guard  # noqa: E402
import schema_check  # noqa: E402
from verdict import VERDICT_BLOCKED, VERDICT_NEEDS_REVIEW, normalize_flags, unresolved  # noqa: E402

GENERATOR = "landing-page-factory/2.0.0"
DEFAULT_ORDER = ["hero", "problem", "mechanism", "features", "proof", "pricing", "faq", "cta_close"]
SECTION_IDS = {
    "problem": "problem", "mechanism": "how-it-works", "features": "features", "proof": "proof",
    "pricing": "pricing", "faq": "faq", "cta_close": "get-started",
}
NAV_LABELS = {"problem": "Problem", "mechanism": "How it works", "features": "Features", "proof": "Proof", "pricing": "Pricing", "faq": "FAQ"}
DEFAULT_HEADINGS = {
    "problem": "The problem", "mechanism": "How it works", "features": "What you get",
    "proof": "Proof", "pricing": "Pricing", "faq": "Questions",
}
SAFE_HREF = re.compile(r"^(https?://[^\s\"'<>]+|mailto:[^\s\"'<>]+|tel:[+\d\s().-]+|#[A-Za-z][\w-]*)$")
FONT_ALLOWLIST = REPO_ROOT / "skills" / "page-build" / "references" / "google-fonts.txt"
SYSTEM_SANS = 'ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif'
SYSTEM_SERIF = 'ui-serif, Georgia, Cambria, "Times New Roman", serif'


# ----------------------------------------------------------------- utilities

def esc(text) -> str:
    return html.escape(str(text or ""), quote=True)


def strip_markers(text: str) -> str:
    return re.sub(r"\s*\[proof:[^\]]*\]", "", text or "").strip()


def inline(text: str) -> str:
    """Escape, then allow **bold** and *em* only."""
    out = esc(strip_markers(text))
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", out)
    return out


def image_size(path: Path) -> tuple[int, int] | None:
    try:
        data = path.read_bytes()[:65536]
    except OSError:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", data[6:10])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X":
            w = int.from_bytes(data[24:27], "little") + 1
            h = int.from_bytes(data[27:30], "little") + 1
            return w, h
        if chunk == b"VP8 ":
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L":
            b = data[21:25]
            w = 1 + (((b[1] & 0x3F) << 8) | b[0])
            h = 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
            return w, h
    if data[:2] == b"\xff\xd8":
        full = path.read_bytes()
        i = 2
        while i < len(full) - 9:
            if full[i] != 0xFF:
                i += 1
                continue
            marker = full[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", full[i + 5:i + 9])
                return w, h
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg_len = struct.unpack(">H", full[i + 2:i + 4])[0]
            i += 2 + seg_len
    return None


# ------------------------------------------------------------- copy parsing

def parse_sections(markdown: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current = None
    for line in markdown.splitlines():
        if line.startswith("## "):
            current = line[3:].strip().lower()
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def section_for(sections: dict[str, str], *names: str) -> str:
    for name in names:
        for key, value in sections.items():
            if key == name or key.startswith(name + " ") or key.startswith(name + "/"):
                return value
    return ""


def sub_blocks(text: str) -> tuple[str, dict[str, str]]:
    """Split a section into (text before any ###, {sub heading: block})."""
    parts = re.split(r"^### +(.+)$", text, flags=re.M)
    head = parts[0].strip()
    blocks = {}
    for i in range(1, len(parts), 2):
        blocks[parts[i].strip().lower()] = parts[i + 1].strip()
    return head, blocks


def first_line(block: str, prefix: str | None = None) -> str:
    lines = [l.strip() for l in (block or "").splitlines() if l.strip()]
    if prefix:
        for l in lines:
            if l.lower().startswith(prefix.lower() + ":"):
                return l.split(":", 1)[1].strip()
    for l in lines:
        if not re.match(r"^\d+\.\s", l) and not l.lower().startswith(("reason:",)):
            return l
    return ""


def paragraphs(block: str) -> list[str]:
    out = []
    for chunk in re.split(r"\n\s*\n", block or ""):
        lines = [l.strip() for l in chunk.splitlines() if l.strip()]
        lines = [l for l in lines if not l.startswith("- ") and not re.match(r"^\d+\.\s", l)
                 and not re.match(r"^(primary|secondary)( cta)?:|^friction reducer:", l, re.I)]
        if lines:
            out.append(" ".join(lines))
    return out


def bullets(block: str) -> list[str]:
    return [l.strip()[2:].strip() for l in (block or "").splitlines() if l.strip().startswith("- ")]


def steps(block: str) -> list[str]:
    return [re.sub(r"^\d+\.\s+", "", l.strip()) for l in (block or "").splitlines() if re.match(r"^\d+\.\s+", l.strip())]


def faqs(block: str) -> list[dict]:
    items, q, a = [], None, []
    for line in (block or "").splitlines():
        s = line.strip()
        if s.startswith("Q:"):
            if q:
                items.append({"q": q, "a": " ".join(a).strip()})
            q, a = s[2:].strip(), []
        elif s.startswith("A:"):
            a.append(s[2:].strip())
        elif q and s and not s.startswith("#"):
            a.append(s)
    if q:
        items.append({"q": q, "a": " ".join(a).strip()})
    return [i for i in items if i["q"] and i["a"]]


def parse_copy(text: str) -> dict:
    s = parse_sections(text)
    _, hero = sub_blocks(section_for(s, "hero"))

    def part(*names):
        head, blocks = sub_blocks(section_for(s, *names))
        heading_block = blocks.get("heading", "").strip()
        heading = first_line(heading_block)
        # Text under "### Heading" after its first line belongs to the section body.
        rest = heading_block.split("\n", 1)[1].strip() if "\n" in heading_block else ""
        body = "\n\n".join([head, rest] + [v for k, v in blocks.items() if k != "heading"]).strip()
        return heading, body

    problem_h, problem = part("problem")
    mech_h, mech = part("mechanism")
    feat_h, feat = part("features")
    proof_h, proof = part("proof")
    pricing_h, pricing = part("pricing")
    faq_h, faq = part("objections", "faq")
    close_h, close = part("final cta")
    meta_block = section_for(s, "page metadata")
    headline_block = hero.get("headline options") or hero.get("headline") or ""
    return {
        "headline": first_line(headline_block, "recommended") if "recommended:" in headline_block.lower() else first_line(headline_block),
        "subheadline": first_line(hero.get("subheadline", "")),
        "cta_primary": first_line(hero.get("cta", ""), "primary") if "primary:" in hero.get("cta", "").lower() else "",
        "cta_secondary": first_line(hero.get("cta", ""), "secondary") if "secondary:" in hero.get("cta", "").lower() else "",
        "trust_cue": first_line(hero.get("above-fold trust cue", "")),
        "problem": {"heading": problem_h, "paragraphs": paragraphs(problem), "bullets": bullets(problem)},
        "mechanism": {"heading": mech_h, "paragraphs": paragraphs(mech), "steps": steps(mech)},
        "features": {"heading": feat_h, "paragraphs": paragraphs(feat), "bullets": bullets(feat)},
        "proof": {"heading": proof_h, "paragraphs": paragraphs(proof)},
        "pricing": {"heading": pricing_h, "paragraphs": paragraphs(pricing)},
        "faq": {"heading": faq_h, "items": faqs(faq)},
        "close": {
            "heading": close_h,
            "paragraphs": paragraphs(close),
            "friction": first_line(close, "friction reducer") if "friction reducer:" in close.lower() else "",
        },
        "seo_title": first_line(meta_block, "seo title") if "seo title:" in meta_block.lower() else "",
        "meta_description": first_line(meta_block, "meta description") if "meta description:" in meta_block.lower() else "",
    }


# ------------------------------------------------------------------ palette

def _hex(value) -> str | None:
    if not isinstance(value, str):
        return None
    v = value.strip().lower()
    if re.fullmatch(r"#[0-9a-f]{3}", v):
        v = "#" + "".join(c * 2 for c in v[1:])
    return v if re.fullmatch(r"#[0-9a-f]{6}", v) else None


def luminance(hex_color: str) -> float:
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a: str, b: str, t: float) -> str:
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def readable_on(bg: str, candidates: tuple[str, ...]) -> str:
    """First candidate with AA contrast on bg, else the highest-contrast one (black or white always reaches 4.5)."""
    for c in candidates:
        if contrast(c, bg) >= 4.5:
            return c
    return max(candidates, key=lambda c: contrast(c, bg))


def apply_palette(palette: dict, flags: list[str]) -> dict:
    colors = palette.get("colors") or {}
    bg = _hex(colors.get("background")) or "#ffffff"
    ink = _hex(colors.get("textPrimary") or colors.get("text") or colors.get("text_primary")) or "#111111"
    accent = _hex(colors.get("primary") or colors.get("accent")) or ink
    if contrast(ink, bg) < 4.5:
        best = readable_on(bg, ("#111111", "#ffffff", "#000000"))
        flags.append(f"Brand text color {ink} on {bg} fails WCAG AA; the page uses {best} instead.")
        ink = best
    accent_ink = readable_on(accent, ("#ffffff", "#111111", "#000000"))
    muted = mix(ink, bg, 0.28)
    if contrast(muted, bg) < 4.5:
        muted = ink
    surface = mix(bg, ink, 0.04)
    if contrast(ink, surface) < 4.5 or contrast(muted, surface) < 4.5:
        surface = bg
    line = mix(bg, ink, 0.16)
    link = accent if contrast(accent, bg) >= 4.5 and contrast(accent, surface) >= 4.5 else ink
    return {"bg": bg, "ink": ink, "muted": muted, "surface": surface, "line": line,
            "accent": accent, "accent_ink": accent_ink, "link": link}


def font_families(palette: dict) -> tuple[str | None, str | None]:
    fonts = palette.get("fonts") or []
    heading = body = None
    if isinstance(fonts, dict):
        heading = fonts.get("headline") or fonts.get("heading") or fonts.get("display")
        body = fonts.get("body") or heading
    elif isinstance(fonts, list):
        for f in fonts:
            if not isinstance(f, dict) or not f.get("family"):
                continue
            role = str(f.get("role") or "").lower()
            if role in ("heading", "headline", "display") and not heading:
                heading = f["family"]
            elif role in ("body", "text", "paragraph") and not body:
                body = f["family"]
        first = next((f.get("family") for f in fonts if isinstance(f, dict) and f.get("family")), None)
        heading, body = heading or first, body or first
    clean = lambda v: str(v).split(",")[0].strip().strip("'\"") if v else None  # noqa: E731
    return clean(heading), clean(body)


def google_fonts() -> set[str]:
    if not FONT_ALLOWLIST.exists():
        return set()
    return {l.strip() for l in FONT_ALLOWLIST.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}


def font_plan(palette: dict, flags: list[str]) -> dict:
    heading, body = font_families(palette)
    allow = google_fonts()
    loaded, stacks = [], {}
    for role, family in (("heading", heading), ("body", body)):
        if family and family in allow:
            if family not in loaded:
                loaded.append(family)
            stacks[role] = f'"{family}", {SYSTEM_SANS}'
        else:
            if family:
                flags.append(f"Brand font '{family}' is not on the Google Fonts allowlist; the page uses a system font stack. Self-host it if you have a license.")
            stacks[role] = SYSTEM_SANS
    link = ""
    if loaded:
        fams = "&".join("family=" + f.replace(" ", "+") + ":wght@400;600;700" for f in loaded)
        link = f"https://fonts.googleapis.com/css2?{fams}&display=swap"
    return {"heading": heading, "body": body, "loaded": loaded, "stacks": stacks, "link": link}


# ------------------------------------------------------------------- images

def load_shots(page_dir: Path, flags: list[str]) -> tuple[list[dict], bool]:
    manifest = lpf_paths.load_json(page_dir / "visuals" / "manifest.json")
    shots: list[dict] = []
    if manifest:
        for shot in manifest.get("shots", []):
            if shot.get("status") not in ("completed", "operator_supplied"):
                continue
            raw = str(shot.get("local_path") or "")
            candidates = [page_dir / raw, page_dir / "visuals" / Path(raw).name] if raw and not Path(raw).is_absolute() else []
            if raw and Path(raw).is_absolute():
                candidates = [page_dir / "visuals" / Path(raw).name]
            path = next((c.resolve() for c in candidates if c.exists()), None)
            if not path or not str(path).startswith(str(page_dir.resolve()) + "/"):
                flags.append(f"Visual '{shot.get('shot_id')}' is listed in the manifest but its file is missing.")
                continue
            shots.append({**shot, "path": path.relative_to(page_dir.resolve()).as_posix(), "abs": path})
    else:
        vdir = page_dir / "visuals"
        for path in sorted(vdir.iterdir()) if vdir.is_dir() else []:
            if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                shots.append({"shot_id": path.stem, "section": None, "preservation_class": "concept_support",
                              "status": "completed", "path": f"visuals/{path.name}", "abs": path})
        if shots:
            flags.append("No visuals/manifest.json: images are treated as illustrative (concept_support) until a manifest records their class.")
    for s in shots:
        size = image_size(s["abs"])
        s["width"], s["height"] = size if size else (1200, 800)
        if not size:
            flags.append(f"Couldn't read the size of {s['path']}; width/height default to 1200x800.")
    return shots, bool(manifest)


def pick_slots(shots: list[dict]) -> dict:
    def sec(s):
        return f"{s.get('section') or ''} {s.get('shot_id') or ''}".lower()
    used: set[str] = set()

    def take(pred):
        for s in shots:
            if s["shot_id"] not in used and pred(s):
                used.add(s["shot_id"])
                return s
        return None

    hero = take(lambda s: "hero" in sec(s)) or take(lambda s: True)
    mechanism = take(lambda s: "mechanism" in sec(s) or "how-it-works" in sec(s)) or take(
        lambda s: s.get("preservation_class") in ("exact_product", "concept_support"))
    lifestyle = take(lambda s: s.get("preservation_class") == "branded_environment") or take(lambda s: "lifestyle" in sec(s))
    return {"hero": hero, "mechanism": mechanism, "lifestyle": lifestyle}


def alt_for(shot: dict, brand: str, flags: list[str]) -> str:
    if shot.get("alt"):
        return str(shot["alt"]).strip()
    flags.append(f"Image '{shot['shot_id']}' has no alt text in the visual manifest; a generic one was used.")
    cls = shot.get("preservation_class")
    if cls == "exact_product":
        return f"{brand} product"
    if cls == "branded_environment":
        return f"{brand} in use"
    return f"Illustration for {brand}"


def figure(shot: dict | None, brand: str, flags: list[str], *, eager: bool = False, framed: bool = False) -> str:
    if not shot:
        return ""
    alt = alt_for(shot, brand, flags)
    illustrative = shot.get("preservation_class") == "concept_support"
    attrs = [
        f'src="{esc(shot["path"])}"', f'alt="{esc(alt)}"', f'width="{shot["width"]}"', f'height="{shot["height"]}"',
        f'data-preservation-class="{esc(shot.get("preservation_class") or "")}"',
    ]
    if illustrative:
        attrs.append('data-illustrative="true"')
    attrs.append('loading="eager" fetchpriority="high"' if eager else 'loading="lazy" decoding="async"')
    caption = '<figcaption class="media-note">Illustration</figcaption>' if illustrative else ""
    cls = "media framed" if framed else "media"
    return f'<figure class="{cls}"><img {" ".join(attrs)} />{caption}</figure>'


# ------------------------------------------------------------------ CTAs

def resolve_ctas(strategy: dict, copy: dict, hard_fails: list[str]) -> tuple[dict | None, dict | None]:
    inventory = [c for c in strategy.get("cta_inventory") or [] if isinstance(c, dict) and c.get("text")]
    core_dest = (strategy.get("core") or {}).get("cta_destination") or ""
    primary_item = next((c for c in inventory if c.get("role") == "primary"), inventory[0] if inventory else None)
    primary = None
    if primary_item:
        dest = primary_item.get("destination") or core_dest
        primary = {"text": copy.get("cta_primary") or primary_item["text"], "destination": dest}
    if not primary or not primary["destination"]:
        hard_fails.append("CTA missing: strategy.cta_inventory needs a primary CTA with a destination (the builder never invents one).")
        return None, None
    if not SAFE_HREF.match(primary["destination"]):
        hard_fails.append(f"CTA destination has an unsafe or invalid scheme: {primary['destination']!r}")
        return None, None
    secondary = None
    sec_item = next((c for c in inventory if c.get("role") == "secondary"), None)
    if sec_item and sec_item.get("destination") and sec_item["destination"] != primary["destination"] and SAFE_HREF.match(sec_item["destination"]):
        secondary = {"text": copy.get("cta_secondary") or sec_item["text"], "destination": sec_item["destination"]}
    return primary, secondary


def cta_buttons(primary: dict | None, secondary: dict | None) -> str:
    if not primary:
        return ""
    out = [f'<a class="button primary" href="{esc(primary["destination"])}">{esc(primary["text"])}</a>']
    if secondary:
        out.append(f'<a class="button secondary" href="{esc(secondary["destination"])}">{esc(secondary["text"])}</a>')
    return f'<div class="actions">{"".join(out)}</div>'


# ------------------------------------------------------------------ sections

def section_head(heading: str, intro: list[str]) -> str:
    paras = "".join(f"<p>{inline(p)}</p>" for p in intro)
    return f'<div class="section-head"><h2>{inline(heading)}</h2>{paras}</div>'


def render_sections(ctx: dict) -> tuple[dict[str, str], list[str]]:
    copy, strategy, brand, flags = ctx["copy"], ctx["strategy"], ctx["brand"], ctx["flags"]
    out: dict[str, str] = {}

    p = copy["problem"]
    if p["paragraphs"] or p["bullets"]:
        items = "".join(f"<li>{inline(b)}</li>" for b in p["bullets"])
        out["problem"] = section_head(p["heading"] or DEFAULT_HEADINGS["problem"], p["paragraphs"]) + (
            f'<ul class="ticks">{items}</ul>' if items else "")

    m = copy["mechanism"]
    if m["paragraphs"] or m["steps"]:
        step_html = "".join(
            f'<li class="step"><span class="step-num">{i}</span><span>{inline(s)}</span></li>' for i, s in enumerate(m["steps"], 1)
        )
        body = section_head(m["heading"] or DEFAULT_HEADINGS["mechanism"], m["paragraphs"])
        if step_html:
            body += f'<ol class="steps">{step_html}</ol>'
        media = figure(ctx["slots"]["mechanism"], brand, flags)
        out["mechanism"] = f'<div class="split"><div>{body}</div>{media}</div>' if media else body

    f = copy["features"]
    feature_items = f["bullets"] or [x for x in strategy.get("features") or [] if isinstance(x, str)]
    if feature_items:
        items = "".join(f"<li>{inline(x)}</li>" for x in feature_items)
        out["features"] = section_head(f["heading"] or DEFAULT_HEADINGS["features"], f["paragraphs"]) + f'<ul class="feature-grid">{items}</ul>'

    proof_items = ctx["proof_items"]
    quotes = [i for i in proof_items if i.get("class") == "testimonial" and i.get("exact_quote")]
    stats = [i for i in proof_items if i.get("class") not in ("testimonial", "pricing", "logo") and i.get("text")]
    if quotes or stats:
        body = section_head(copy["proof"]["heading"] or DEFAULT_HEADINGS["proof"], copy["proof"]["paragraphs"])
        if stats:
            body += '<ul class="proof-stats">' + "".join(f"<li>{esc(strip_markers(i['text']))}</li>" for i in stats) + "</ul>"
        if quotes:
            body += '<div class="quotes">' + "".join(
                f'<figure class="quote"><blockquote><p>{esc(i["exact_quote"])}</p></blockquote>'
                f'<figcaption>{esc(i.get("attribution") or "")}</figcaption></figure>'
                for i in quotes) + "</div>"
        out["proof"] = body

    prices = [i for i in proof_items if i.get("class") == "pricing" and i.get("text")]
    if prices:
        cards = "".join(f'<li class="price">{esc(strip_markers(i["text"]))}</li>' for i in prices)
        out["pricing"] = section_head(copy["pricing"]["heading"] or DEFAULT_HEADINGS["pricing"], copy["pricing"]["paragraphs"]) + f'<ul class="prices">{cards}</ul>'

    if copy["faq"]["items"]:
        items = "".join(f"<details><summary>{inline(i['q'])}</summary><p>{inline(i['a'])}</p></details>" for i in copy["faq"]["items"])
        out["faq"] = section_head(copy["faq"]["heading"] or DEFAULT_HEADINGS["faq"], []) + f'<div class="faq">{items}</div>'

    close = copy["close"]
    close_heading = close["heading"] or (close["paragraphs"][0] if close["paragraphs"] else ctx["headline"])
    close_paras = close["paragraphs"][1:] if not close["heading"] and close["paragraphs"] else close["paragraphs"]
    if close["friction"]:
        close_paras = close_paras + [close["friction"]]
    media = figure(ctx["slots"]["lifestyle"], brand, flags)
    inner = section_head(close_heading, close_paras) + cta_buttons(ctx["primary"], ctx["secondary"])
    out["cta_close"] = f'<div class="split close"><div>{inner}</div>{media}</div>' if media else f'<div class="close">{inner}</div>'

    required = (strategy.get("page_routing") or {}).get("required_sections") or []
    for name in required:
        if name not in out and name != "hero":
            flags.append(f"Required section '{name}' has no content in copy.md or strategy, so it was not rendered.")
    order = [s for s in required if s in out and s not in ("hero", "cta_close")]
    order += [s for s in DEFAULT_ORDER if s in out and s not in order and s not in ("hero", "cta_close")]
    order.append("cta_close")
    return out, order


CSS = """
*,*::before,*::after{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--font-body);line-height:1.55;font-size:1.0625rem}
img{max-width:100%;height:auto;display:block}
a{color:var(--link);text-underline-offset:.18em}
a:hover{text-decoration-thickness:2px}
:focus-visible{outline:3px solid var(--accent);outline-offset:3px;border-radius:4px}
.skip-link{position:absolute;left:-999px;top:0;background:var(--ink);color:var(--bg);padding:.6rem 1rem;z-index:10}
.skip-link:focus{left:1rem;top:1rem}
.container{width:min(1120px,100% - 2.5rem);margin-inline:auto}
.demo-notice{margin:0;padding:.55rem 1rem;text-align:center;font-size:.875rem;background:var(--surface);color:var(--ink);border-bottom:1px solid var(--line)}
.site-header{border-bottom:1px solid var(--line);background:var(--bg)}
.site-header .container{display:flex;align-items:center;justify-content:space-between;gap:1rem;padding-block:.9rem;flex-wrap:wrap}
.brand{font-family:var(--font-heading);font-weight:700;font-size:1.125rem;color:var(--ink);text-decoration:none}
.site-nav{display:flex;gap:1.1rem;flex-wrap:wrap}
.site-nav a{color:var(--muted);text-decoration:none;font-size:.95rem}
.site-nav a:hover{color:var(--ink);text-decoration:underline}
h1,h2,h3{font-family:var(--font-heading);line-height:1.1;letter-spacing:-.02em;margin:0 0 .6em}
h1{font-size:clamp(2.3rem,5.5vw,4.2rem);max-width:16ch}
h2{font-size:clamp(1.7rem,3.4vw,2.6rem)}
section{padding-block:clamp(3rem,7vw,5.5rem)}
section:nth-of-type(even){background:var(--surface)}
.hero .container{display:grid;grid-template-columns:1.05fr .95fr;gap:clamp(1.5rem,4vw,3.5rem);align-items:center}
.hero .sub{font-size:1.2rem;color:var(--muted);max-width:54ch}
.trust{color:var(--muted);font-size:.95rem;margin-top:1rem}
.actions{display:flex;flex-wrap:wrap;gap:.75rem;margin-top:1.5rem}
.button{display:inline-flex;align-items:center;justify-content:center;min-height:48px;padding:.7rem 1.35rem;border-radius:999px;font-weight:700;text-decoration:none;border:2px solid var(--accent)}
.button.primary{background:var(--accent);color:var(--accent-ink)}
.button.secondary{background:transparent;color:var(--ink);border-color:var(--line)}
.media{margin:0}
.media img{border-radius:18px;width:100%;object-fit:cover}
.media.framed{padding:.6rem;border:1px solid var(--line);border-radius:24px;background:var(--surface)}
.media-note{font-size:.8rem;color:var(--muted);margin-top:.5rem}
.section-head{max-width:62ch;margin-bottom:1.75rem}
.section-head p{color:var(--muted)}
.split{display:grid;grid-template-columns:1fr 1fr;gap:clamp(1.5rem,4vw,3.5rem);align-items:center}
.ticks{padding-left:1.2rem;display:grid;gap:.5rem;max-width:62ch}
.steps{list-style:none;padding:0;margin:0;display:grid;gap:.9rem;counter-reset:none}
.step{display:grid;grid-template-columns:auto 1fr;gap:.9rem;align-items:start;padding:1rem;border:1px solid var(--line);border-radius:14px;background:var(--bg)}
.step-num{display:grid;place-items:center;width:2rem;height:2rem;border-radius:10px;background:var(--accent);color:var(--accent-ink);font-weight:700}
.feature-grid{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:1rem}
.feature-grid li{padding:1.1rem 1.2rem;border:1px solid var(--line);border-radius:14px;background:var(--bg)}
.proof-stats{list-style:none;padding:0;margin:0 0 1.5rem;display:flex;flex-wrap:wrap;gap:.75rem}
.proof-stats li{padding:.7rem 1rem;border:1px solid var(--line);border-radius:999px;font-weight:600}
.quotes{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:1rem}
.quote{margin:0;padding:1.4rem;border:1px solid var(--line);border-radius:16px;background:var(--bg)}
.quote blockquote{margin:0 0 .8rem;font-size:1.15rem}
.quote figcaption{color:var(--muted);font-size:.95rem}
.prices{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:1rem}
.price{padding:1.3rem;border:1px solid var(--line);border-radius:16px;font-weight:600}
.faq{display:grid;gap:.75rem;max-width:72ch}
.faq details{border:1px solid var(--line);border-radius:12px;padding:1rem 1.2rem;background:var(--bg)}
.faq summary{cursor:pointer;font-weight:700}
.site-footer{border-top:1px solid var(--line);padding-block:2rem;color:var(--muted);font-size:.9rem}
.site-footer p{margin:.25rem 0}
@media (max-width:860px){.hero .container,.split{grid-template-columns:1fr}h1{max-width:none}}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""


def render_page(ctx: dict) -> str:
    pal, fonts, strategy, copy = ctx["palette"], ctx["fonts"], ctx["strategy"], ctx["copy"]
    brand = ctx["brand"]
    sections, order = render_sections(ctx)
    ctx["sections_present"] = ["hero"] + order
    nav = "".join(
        f'<a href="#{SECTION_IDS[s]}">{NAV_LABELS[s]}</a>' for s in order if s in NAV_LABELS
    )
    hero_media = figure(ctx["slots"]["hero"], brand, ctx["flags"], eager=True, framed=strategy.get("page_type") == "saas_app")
    trust = f'<p class="trust">{inline(copy["trust_cue"])}</p>' if copy["trust_cue"] else ""
    sub = f'<p class="sub">{inline(ctx["subheadline"])}</p>' if ctx["subheadline"] else ""
    body_sections = "\n".join(
        f'<section id="{SECTION_IDS[name]}" aria-labelledby="{SECTION_IDS[name]}-title"><div class="container">'
        + sections[name].replace("<h2>", f'<h2 id="{SECTION_IDS[name]}-title">', 1)
        + "</div></section>"
        for name in order
    )
    head_meta = [
        '<meta charset="utf-8" />',
        '<meta name="viewport" content="width=device-width, initial-scale=1" />',
        f"<title>{esc(ctx['seo_title'])}</title>",
        f'<meta name="description" content="{esc(ctx["meta_description"])}" />' if ctx["meta_description"] else "",
        f'<meta property="og:title" content="{esc(ctx["headline"])}" />',
        f'<meta property="og:description" content="{esc(ctx["meta_description"])}" />' if ctx["meta_description"] else "",
        '<meta property="og:type" content="website" />',
        f'<meta name="generator" content="{GENERATOR}" />',
    ]
    if ctx["og_image"]:
        head_meta.append(f'<meta property="og:image" content="{esc(ctx["og_image"])}" />')
    if fonts["link"]:
        head_meta += [
            '<link rel="preconnect" href="https://fonts.googleapis.com" />',
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />',
            f'<link rel="stylesheet" href="{esc(fonts["link"])}" />',
        ]
    variables = (
        f":root{{--bg:{pal['bg']};--ink:{pal['ink']};--muted:{pal['muted']};--surface:{pal['surface']};"
        f"--line:{pal['line']};--accent:{pal['accent']};--accent-ink:{pal['accent_ink']};--link:{pal['link']};"
        f"--font-heading:{fonts['stacks']['heading']};--font-body:{fonts['stacks']['body']}}}"
    )
    demo = strategy.get("demo_notice")
    demo_html = f'<p class="demo-notice" role="note">{inline(demo)}</p>' if demo else ""
    header_cta = f'<a class="button primary" href="{esc(ctx["primary"]["destination"])}">{esc(ctx["primary"]["text"])}</a>' if ctx["primary"] else ""
    footer_demo = f"<p>{inline(demo)}</p>" if demo else ""
    return "\n".join([
        "<!DOCTYPE html>",
        f'<html lang="{esc(ctx["locale"])}">',
        "<head>",
        "\n".join(m for m in head_meta if m),
        f"<style>{variables}{CSS.strip()}</style>",
        "</head>",
        "<body>",
        '<a class="skip-link" href="#main">Skip to content</a>',
        demo_html,
        f'<header class="site-header"><div class="container"><a class="brand" href="#top">{esc(brand)}</a>'
        + (f'<nav class="site-nav" aria-label="Page sections">{nav}</nav>' if nav else "")
        + f"{header_cta}</div></header>",
        '<main id="main">',
        f'<section class="hero" id="top"><div class="container"><div>'
        f"<h1>{inline(ctx['headline'])}</h1>{sub}{cta_buttons(ctx['primary'], ctx['secondary'])}{trust}</div>{hero_media}</div></section>",
        body_sections,
        "</main>",
        f'<footer class="site-footer"><div class="container"><p>© {esc(brand)}</p>{footer_demo}</div></footer>',
        "</body>",
        "</html>",
        "",
    ]).replace("\n\n", "\n")


# --------------------------------------------------------------- QA checks

def build_checks(page_html: str, palette: dict, primary: dict | None, locale: str) -> list[dict]:
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.h1 = 0
            self.imgs = []
            self.tags = set()
            self.ids = set()
            self.anchors = []
            self.lang = None

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            self.tags.add(tag)
            if tag == "html":
                self.lang = a.get("lang")
            if tag == "h1":
                self.h1 += 1
            if tag == "img":
                self.imgs.append(a)
            if a.get("id"):
                self.ids.add(a["id"])
            if tag == "a" and (a.get("href") or "").startswith("#"):
                self.anchors.append(a["href"][1:])

    p = P()
    p.feed(page_html)
    checks = [
        ("exactly one h1", p.h1 == 1),
        ("html lang set", p.lang == locale),
        ("header, main and footer present", {"header", "main", "footer"} <= p.tags),
        (":focus-visible style present", ":focus-visible" in page_html),
        ("every img has alt, width and height", all(i.get("alt") and i.get("width") and i.get("height") for i in p.imgs)),
        ("no dead in-page anchors", all(a in p.ids for a in p.anchors)),
        ("primary CTA present with a safe destination", bool(primary)),
        ("text/background contrast >= 4.5", contrast(palette["ink"], palette["bg"]) >= 4.5),
        ("muted text contrast >= 4.5", contrast(palette["muted"], palette["bg"]) >= 4.5),
        ("button text contrast >= 4.5", contrast(palette["accent_ink"], palette["accent"]) >= 4.5),
        ("no absolute local paths", not re.search(r"(?:src|href)=\"(?:/|file:)", page_html)),
    ]
    return [{"check": name, "pass": bool(ok)} for name, ok in checks]


def render_qa(page_name: str, auto: dict, guard: dict, flags: list[dict]) -> str:
    lines = [
        f"# QA Report: {page_name}",
        f"Generated: {auto['build_date']} (builder scaffold; the page-qa stage writes the final verdict)",
        "",
        "| Dimension | Score | Threshold | Result | Notes |",
        "|---|---:|---:|---|---|",
    ]
    for d in auto["dimensions"]:
        lines.append(f"| {d['name']} | - | {d['threshold']} | {d['result']} | {d['notes']} |")
    lines += ["", "## Proof guard", f"- status: {guard['status']}"]
    errors = [f for f in guard["findings"] if f["severity"] == "error"]
    for f in errors:
        lines.append(f"- {f['rule']}: {f['text']}")
    lines += ["", "## Hard fails"]
    lines += [f"- {h}" for h in auto["hard_fails"]] or ["- None"]
    lines += ["", "## Unresolved review flags"]
    open_flags = [f for f in flags if not f["resolved"]]
    lines += [f"- [{f['id']}] {f['text']}" for f in open_flags] or ["- None"]
    lines += ["", "## Automated build checks"]
    lines += [f"- {'pass' if c['pass'] else 'FAIL'}: {c['check']}" for c in auto["build_checks"]]
    lines += [
        "",
        "## Required before ship",
        "1. Run the page-qa skill: score the manual dimensions against skills/page-qa/references/eval-rubric.md.",
        "2. Resolve or accept every review flag (set resolved: true and resolved_by in strategy.json).",
        "3. Only page-qa may change the verdict below, and only to shippable when the proof guard passed and every dimension passed.",
        "",
        "## Verdict",
        f"- {auto['verdict']}",
        "",
    ]
    return "\n".join(lines)


# ------------------------------------------------------------------- main

def build(page_dir: Path, brand_dir: Path | None, build_date: str, public_base_url: str | None) -> dict:
    flags_text: list[str] = []
    hard_fails: list[str] = []
    strategy = lpf_paths.load_json(page_dir / "strategy.json")
    if strategy is None:
        raise SystemExit(f"error: {page_dir / 'strategy.json'} is missing; run page-strategy first")
    for err in schema_check.validate(strategy, schema_check.load_schema("strategy"))[:10]:
        hard_fails.append(f"strategy.json schema: {err}")
    brand_dir = brand_dir or lpf_paths.resolve_brand_dir(page_dir, strategy)
    palette = lpf_paths.load_json(brand_dir / "palette.json", {}) if brand_dir else {}
    if not palette:
        flags_text.append("No palette.json for this brand; neutral colors were used.")
    copy_path = page_dir / "copy.md"
    copy = parse_copy(copy_path.read_text(encoding="utf-8") if copy_path.exists() else "")

    brand = strategy.get("brand") or "Brand"
    headline = strip_markers(copy["headline"])
    if not headline:
        hard_fails.append("Headline missing: copy.md needs a HERO section with a headline (the builder never writes one).")
        headline = brand
    if not (strategy.get("mechanism") or {}).get("unique_mechanism"):
        hard_fails.append("Mechanism missing: strategy.mechanism.unique_mechanism is empty.")
    primary, secondary = resolve_ctas(strategy, copy, hard_fails)

    pal = apply_palette(palette or {}, flags_text)
    fonts = font_plan(palette or {}, flags_text)
    shots, manifest_present = load_shots(page_dir, flags_text)
    slots = pick_slots(shots)
    proof_items = [i for i in strategy.get("proof_inventory") or [] if isinstance(i, dict) and proof_guard.renderable(i)]
    withheld = [
        {"id": i.get("id"), "provenance": i.get("provenance")}
        for i in strategy.get("proof_inventory") or [] if isinstance(i, dict) and not proof_guard.renderable(i)
    ]
    for shot in shots:
        if (shot.get("fallback") or {}).get("attempted"):
            flags_text.append(f"Image '{shot['shot_id']}' came from the fallback provider ({shot.get('provider')}); check it by eye.")

    og_image = None
    base = (public_base_url or (strategy.get("publish") or {}).get("base_url") or "").rstrip("/")
    if base.startswith("https://") and slots["hero"]:
        og_image = f"{base}/{slots['hero']['path']}"

    ctx = {
        "strategy": strategy, "copy": copy, "brand": brand, "flags": flags_text,
        "palette": pal, "fonts": fonts, "slots": slots, "proof_items": proof_items,
        "primary": primary, "secondary": secondary, "headline": headline,
        "subheadline": strip_markers(copy["subheadline"]),
        "seo_title": strip_markers(copy["seo_title"]) or f"{brand}: {headline}",
        "meta_description": strip_markers(copy["meta_description"] or copy["subheadline"]),
        "locale": strategy.get("locale") or "en",
        "og_image": og_image,
    }
    page_html = render_page(ctx)
    (page_dir / "index.html").write_text(page_html, encoding="utf-8")

    guard = proof_guard.check(page_dir, brand_dir, checked_at=build_date)
    lpf_paths.dump_json(page_dir / "proof-guard.json", guard)

    flags = normalize_flags(list(strategy.get("review_flags") or []) + flags_text)
    checks = build_checks(page_html, pal, primary, ctx["locale"])
    build_ok = all(c["pass"] for c in checks)
    mechanism_ok = "mechanism" in ctx["sections_present"] and bool((strategy.get("mechanism") or {}).get("unique_mechanism"))
    dimensions = [
        {"name": "mechanism preservation", "threshold": 8, "result": "pass" if mechanism_ok else "fail",
         "notes": "Mechanism section rendered from copy." if mechanism_ok else "No mechanism section or no unique_mechanism."},
        {"name": "proof discipline", "threshold": 9, "result": "pass" if guard["status"] == "pass" else "fail",
         "notes": f"Proof guard {guard['status']} ({guard['counts']['errors']} errors)."},
        {"name": "trust cue preservation", "threshold": 8, "result": "manual", "notes": "Check against strategy.preservation.trust_cues."},
        {"name": "copy sharpness", "threshold": 8, "result": "manual", "notes": "Agent review against the rubric."},
        {"name": "visual fidelity", "threshold": 8, "result": "manual",
         "notes": "Check each image against its preservation class." if shots else "No images; check the layout reads without them."},
        {"name": "build quality", "threshold": 8, "result": "pass" if build_ok else "fail",
         "notes": "All automated build checks passed." if build_ok else "Automated build checks failed (see below)."},
        {"name": "anti-slop compliance", "threshold": 8, "result": "manual", "notes": "Review against skills/page-build/references/anti-slop.md."},
    ]
    any_fail = any(d["result"] == "fail" for d in dimensions)
    verdict = VERDICT_BLOCKED if (hard_fails or guard["status"] != "pass" or any_fail) else VERDICT_NEEDS_REVIEW
    auto = {
        "schema": "landing-page-factory/qa-auto@1",
        "page": page_dir.name,
        "build_date": build_date,
        "verdict": verdict,
        "hard_fails": hard_fails,
        "dimensions": dimensions,
        "build_checks": checks,
        "proof_guard": guard["status"],
        "unresolved_flags": [f["id"] for f in unresolved(flags)],
    }
    lpf_paths.dump_json(page_dir / "qa-auto.json", auto)
    (page_dir / "qa.md").write_text(render_qa(page_dir.name, auto, guard, flags), encoding="utf-8")

    def shot_meta(s):
        return {
            "shot_id": s["shot_id"], "section": s.get("section"), "preservation_class": s.get("preservation_class"),
            "path": s["path"], "width": s["width"], "height": s["height"],
            "illustrative": s.get("preservation_class") == "concept_support",
            "provider": s.get("provider"), "model": s.get("model"), "model_tier": s.get("model_tier"),
            "fallback_attempted": bool((s.get("fallback") or {}).get("attempted")),
        }

    meta = {
        "schema": "landing-page-factory/meta@2",
        "generator": GENERATOR,
        "page": page_dir.name,
        "brand": brand,
        "brand_slug": strategy.get("brand_slug"),
        "page_type": strategy.get("page_type"),
        "locale": ctx["locale"],
        "angle": strategy.get("angle"),
        "message_match": strategy.get("message_match"),
        "headline": strip_markers(headline),
        "subheadline": strip_markers(copy["subheadline"]),
        "seo_title": ctx["seo_title"],
        "meta_description": ctx["meta_description"],
        "cta": primary,
        "secondary_cta": secondary,
        "cta_destination": primary["destination"] if primary else None,
        "sections_present": ctx["sections_present"],
        "images_used": [shot_meta(s) for s in shots],
        "image_slots": {k: (v["shot_id"] if v else None) for k, v in slots.items()},
        "visual_manifest_present": manifest_present,
        "proof_items_rendered": [{"id": i.get("id"), "class": i.get("class"), "provenance": i.get("provenance")} for i in proof_items],
        "proof_items_withheld": withheld,
        "review_flags": flags,
        "palette_applied": pal,
        "fonts": {"heading": fonts["heading"], "body": fonts["body"], "loaded": fonts["loaded"]},
        "build_date": build_date,
        "proof_guard": guard["status"],
        "verdict": verdict,
    }
    lpf_paths.dump_json(page_dir / "meta.json", meta)
    return auto


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--page-dir")
    parser.add_argument("--page-name")
    parser.add_argument("--brand-dir")
    parser.add_argument("--build-date", help="Date stamped into the outputs (default: SOURCE_DATE_EPOCH or today, UTC)")
    parser.add_argument("--public-base-url", help="https URL where the page will be hosted (enables an absolute og:image)")
    args = parser.parse_args()
    if not args.page_dir and not args.page_name:
        parser.error("give --page-dir or --page-name")
    page_dir = Path(args.page_dir).resolve() if args.page_dir else lpf_paths.page_dir(args.page_name)
    if not page_dir.is_dir():
        print(f"error: page directory not found: {page_dir}", file=sys.stderr)
        return 1
    build_date = args.build_date or lpf_paths.build_date()
    auto = build(page_dir, Path(args.brand_dir).resolve() if args.brand_dir else None, build_date, args.public_base_url)
    print(f"built {page_dir.name}: verdict {auto['verdict']}, proof guard {auto['proof_guard']}, "
          f"{len(auto['hard_fails'])} hard fail(s), {len(auto['unresolved_flags'])} unresolved flag(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
