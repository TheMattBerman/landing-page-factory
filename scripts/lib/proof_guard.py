"""Proof guard: every factual element on a built page must trace to the source corpus.

Deterministic, offline, stdlib only. Used by scripts/proof-guard.py (CLI) and by
the page builder, which runs it after writing index.html. Any error finding
fails the guard, and a failed guard makes the QA verdict `blocked`.

Rules (finding ids in parentheses):

1. Quotes. Every rendered testimonial's exact_quote must appear in the corpus
   after normalization, with the attribution name within 300 characters
   (quote_untraced, attribution_not_near_quote). Every <blockquote>/<q> and
   every quoted passage of 4+ words in the page text must be in the corpus too.
2. Verified items. A verified_source item's source_ref.snippet must be in the
   corpus (verified_untraced). A manual brief can't verify anything
   (verified_on_manual_brief). Legacy `observed` is treated as verified_source
   only if it passes the same check.
3. Numbers. Every number in the page text (digits, $, %, +, units, and
   spelled-out quantities like "two million") must appear in a rendered proof
   item or allowed claim AND in the corpus (number_untraced). Exempt: step
   numbers in .step-num, years in a © line, and strategy.proof_guard.allow
   entries that carry a reason.
4. Leaks. Text of placeholder_draft, missing, rival_ad_evidence or unattested
   operator_supplied items must not appear on the page (nonshippable_leak).
5. Internal strings (internal_string): review flag, placeholder, TODO, lorem,
   "Use the named proof", "Add branded-environment", {{, }}, [proof:.
6. Forbidden claims from strategy.claims.forbidden (forbidden_claim).
8. Sourced testimonials. brand/testimonials.json may list real testimonials
   that live outside the scraped pages: {"testimonials": [{"quote",
   "attribution", "source_url" (https), "captured_at" (YYYY-MM-DD)}]}. Complete
   entries join the corpus as "testimonials.json" (method sourced_testimonial),
   so a verified_source testimonial can cite them; incomplete entries are
   ignored and reported (testimonial_source_incomplete).
7. Visual honesty. concept_support images need data-illustrative="true" and no
   alt text that asserts real UI (concept_not_marked, concept_alt_claims_real_ui).
"""

from __future__ import annotations

import json
import re
import unicodedata
from html.parser import HTMLParser
from pathlib import Path

SCHEMA = "landing-page-factory/proof-guard@1"

PROVENANCE = (
    "verified_source",
    "derived_source",
    "operator_supplied",
    "placeholder_draft",
    "missing",
    "rival_ad_evidence",
)
LEGACY_VERIFIED = ("observed",)
PROOF_CLASSES = ("testimonial", "stat", "pricing", "guarantee", "logo", "award", "review_count", "other")

NUMBER_RE = re.compile(
    r"\$?\d[\d,.]*\s?(?:%|\+|k\b|m\b|x\b|×|years?\b|days?\b|mm\b|cards?\b|stars?\b|reviews?\b|customers?\b|users?\b|wallets?\b|/mo\b|/yr\b)?",
    re.I,
)
CORE_RE = re.compile(r"\$?\d[\d,.]*(?:\s?[%+])?")
SMALL_WORDS = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
SCALE_WORDS = "hundred|thousand|million|billion|dozen"
QUANTITY_NOUNS = (
    "years?|days?|weeks?|months?|hours?|minutes?|cards?|stars?|reviews?|customers?|users?|wallets?|people|"
    "brands?|teams?|ads?|countries|times|percent|orders?|members?|installs?|downloads?|clients?"
)
SPELLED_RE = re.compile(
    rf"\b(?:(?:{SMALL_WORDS}|a|several|many)[\s-]+)?(?:{SCALE_WORDS})s?\b(?:\s+(?:{QUANTITY_NOUNS})\b)?"
    rf"|\b(?:{SMALL_WORDS})[\s-]+(?:{QUANTITY_NOUNS})\b",
    re.I,
)
QUOTED_RE = re.compile(r"[\"“”]([^\"“”]{3,400})[\"“”]")
INTERNAL_STRINGS = [
    ("review flag", re.compile(r"review flags?", re.I)),
    ("placeholder", re.compile(r"placeholder", re.I)),
    ("TODO", re.compile(r"\bTODO\b")),
    ("lorem", re.compile(r"lorem", re.I)),
    ("Use the named proof", re.compile(r"use the named proof", re.I)),
    ("Add branded-environment", re.compile(r"add branded-environment", re.I)),
    ("{{", re.compile(r"\{\{")),
    ("}}", re.compile(r"\}\}")),
    ("[proof:", re.compile(r"\[proof:", re.I)),
]
REAL_UI_ALT_RE = re.compile(r"screenshot|dashboard showing|actual (?:ui|interface|app|product)|real (?:ui|interface|app)", re.I)
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


# ---------------------------------------------------------------- normalizing

def normalize(text: str) -> str:
    """NFKC, straight quotes, '…' → '...', dashes → '-', collapsed whitespace, casefolded."""
    t = unicodedata.normalize("NFKC", text or "")
    t = (
        t.replace("‘", "'").replace("’", "'").replace("‚", "'").replace("‛", "'")
        .replace("“", '"').replace("”", '"').replace("„", '"').replace("″", '"')
        .replace("…", "...").replace("–", "-").replace("—", "-").replace("−", "-")
        .replace(" ", " ")
    )
    t = re.sub(r"[*_`]", "", t)  # markdown emphasis in corpora
    t = re.sub(r"\s+", " ", t)
    return t.strip().casefold()


def strip_quotes(text: str) -> str:
    return text.strip().strip("\"'").strip()


def contains_number(haystack: str, core: str) -> bool:
    """`core` appears in `haystack` (both normalized) as a whole number."""
    pattern = r"(?<![\d.,])" + re.escape(core) + r"(?![\d]|[.,]\d)"
    return re.search(pattern, haystack) is not None


def number_core(match: str) -> str:
    m = CORE_RE.match(match.strip())
    core = m.group(0) if m else match.strip()
    core = core.rstrip(".,")
    return re.sub(r"\s+", "", core)


# --------------------------------------------------------------- proof items

def item_text(item: dict) -> str:
    return str(item.get("exact_quote") or item.get("text") or "").strip()


def is_attested(item: dict) -> bool:
    return bool(item.get("operator_attested")) and bool(item.get("attested_by")) and bool(item.get("attested_at"))


def renderable(item: dict) -> bool:
    """May the builder put this proof item on the page? (The guard re-checks it against the corpus.)"""
    if not item.get("shippable"):
        return False
    prov = item.get("provenance")
    if prov in ("verified_source",) + LEGACY_VERIFIED:
        return True
    if prov == "derived_source":
        return not re.search(r"\d", item_text(item)) and bool(item.get("derived_from"))
    if prov == "operator_supplied":
        return is_attested(item)
    return False


# ------------------------------------------------------------------- corpus

class Corpus:
    def __init__(self, brand_dir: Path | None):
        self.files: dict[str, str] = {}
        self.methods: dict[str, str] = {}
        self.brand_dir = brand_dir
        self.testimonial_problems: list[str] = []
        if not brand_dir:
            return
        cdir = brand_dir / "corpus"
        index = {}
        if (cdir / "index.json").exists():
            try:
                index = json.loads((cdir / "index.json").read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                index = {}
        entries = index.get("entries", []) if isinstance(index, dict) else []
        listed = {e.get("file"): e for e in entries if isinstance(e, dict) and e.get("file")}
        if cdir.is_dir():
            for path in sorted(cdir.iterdir()):
                if path.suffix.lower() in (".md", ".txt") and path.is_file():
                    entry = listed.get(path.name, {})
                    method = entry.get("method") or ("manual_brief" if path.name == "brief.md" else "unknown")
                    self.files[path.name] = normalize(path.read_text(encoding="utf-8"))
                    self.methods[path.name] = method
        self._load_testimonials(brand_dir / "testimonials.json")

    TESTIMONIALS = "testimonials.json"

    def _load_testimonials(self, path: Path) -> None:
        """Sourced testimonials file: each complete entry becomes corpus text."""
        if not path.is_file():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            self.testimonial_problems.append("testimonials.json is not valid JSON")
            return
        lines = []
        for i, t in enumerate((data or {}).get("testimonials") or []):
            t = t if isinstance(t, dict) else {}
            missing = [k for k in ("quote", "attribution", "source_url", "captured_at") if not str(t.get(k) or "").strip()]
            if not missing and not str(t["source_url"]).startswith("https://"):
                missing.append("https source_url")
            if not missing and not re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", str(t["captured_at"])):
                missing.append("captured_at date")
            if missing:
                self.testimonial_problems.append(f"entry {i}: missing {', '.join(missing)}")
                continue
            lines.append(f"\"{t['quote']}\" {t['attribution']} ({t['source_url']}, captured {t['captured_at']})")
        if lines:
            self.files[self.TESTIMONIALS] = normalize("\n\n".join(lines))
            self.methods[self.TESTIMONIALS] = "sourced_testimonial"

    @property
    def names(self) -> list[str]:
        return sorted(self.files)

    def scraped(self) -> dict[str, str]:
        return {k: v for k, v in self.files.items() if self.methods.get(k) != "manual_brief"}

    def all_text(self) -> str:
        return "\n\n".join(self.files[k] for k in self.names)

    def find(self, snippet: str, scraped_only: bool = False) -> tuple[str, int] | None:
        target = normalize(strip_quotes(snippet))
        if not target:
            return None
        pool = self.scraped() if scraped_only else self.files
        for name in sorted(pool):
            idx = pool[name].find(target)
            if idx >= 0:
                return name, idx
        return None

    def has_number(self, core: str) -> bool:
        return any(contains_number(text, core) for text in self.files.values())

    def has_phrase(self, phrase: str) -> bool:
        p = normalize(phrase)
        return any(p in text for text in self.files.values())


# --------------------------------------------------------------- HTML parsing

class PageText(HTMLParser):
    """Collect visible text segments, quotes, and images from the built page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool, bool, bool]] = []  # (tag, skip, step_num, quote)
        self.segments: list[dict] = []
        self.blockquotes: list[str] = []
        self.images: list[dict] = []
        self.meta_text: list[str] = []
        self._quote_buf: list[str] | None = None
        self._title = False

    def _flags(self) -> tuple[bool, bool, bool]:
        skip = any(s[1] for s in self.stack)
        step = any(s[2] for s in self.stack)
        quote = any(s[3] for s in self.stack)
        return skip, step, quote

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag == "img":
            self.images.append(a)
            return
        if tag == "meta":
            key = (a.get("name") or a.get("property") or "").lower()
            if key in ("description", "og:title", "og:description", "twitter:title", "twitter:description") and a.get("content"):
                self.meta_text.append(a["content"])
            return
        if tag in VOID_TAGS:
            return
        classes = (a.get("class") or "").split()
        skip = tag in ("script", "style", "template", "noscript") or a.get("aria-hidden") == "true"
        self.stack.append((tag, skip, "step-num" in classes, tag in ("blockquote", "q")))
        if tag in ("blockquote", "q") and self._quote_buf is None:
            self._quote_buf = []
        if tag == "title":
            self._title = True

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        if tag == "title":
            self._title = False
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if tag in ("blockquote", "q") and self._quote_buf is not None and not any(s[3] for s in self.stack):
            text = re.sub(r"\s+", " ", "".join(self._quote_buf)).strip()
            if text:
                self.blockquotes.append(text)
            self._quote_buf = None

    def handle_data(self, data):
        skip, step, quote = self._flags()
        if skip or not data.strip():
            return
        self.segments.append({"text": data, "step_num": step, "title": self._title})
        if quote and self._quote_buf is not None:
            self._quote_buf.append(data)


# ------------------------------------------------------------------ the guard

def _finding(rule: str, text: str, location: str, severity: str = "error") -> dict:
    return {"rule": rule, "severity": severity, "text": text[:300], "location": location}


def _visible_text(page: PageText) -> str:
    parts = [s["text"] for s in page.segments] + page.meta_text + [i.get("alt", "") for i in page.images]
    return re.sub(r"\s+", " ", " ".join(parts))


def load_strategy(page_dir: Path) -> dict:
    path = page_dir / "strategy.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def find_brand_dir(page_dir: Path, strategy: dict, explicit: Path | None) -> Path | None:
    if explicit:
        return explicit
    try:
        import lpf_paths  # type: ignore
    except ImportError:  # pragma: no cover
        return page_dir / "brand" if (page_dir / "brand").is_dir() else None
    return lpf_paths.resolve_brand_dir(page_dir, strategy)


def check(page_dir: Path, brand_dir: Path | None = None, checked_at: str | None = None) -> dict:
    page_dir = Path(page_dir)
    strategy = load_strategy(page_dir)
    brand_dir = find_brand_dir(page_dir, strategy, Path(brand_dir) if brand_dir else None)
    corpus = Corpus(brand_dir)
    findings: list[dict] = [
        _finding("testimonial_source_incomplete", f"brand/testimonials.json {p}; entry ignored",
                 "brand/testimonials.json", "warning")
        for p in corpus.testimonial_problems
    ]
    html_path = page_dir / "index.html"
    raw_html = html_path.read_text(encoding="utf-8") if html_path.exists() else ""
    page = PageText()
    page.feed(raw_html)
    page.close()
    visible = _visible_text(page)
    visible_norm = normalize(visible)

    if not raw_html:
        findings.append(_finding("no_page", "index.html is missing", str(html_path.name)))
    if not corpus.files:
        findings.append(_finding("no_corpus", "no corpus files found; nothing can be traced", "brand/corpus/"))

    items = [i for i in strategy.get("proof_inventory", []) if isinstance(i, dict)]
    ids = {i.get("id") for i in items}
    only_brief = bool(corpus.files) and not corpus.scraped()
    rendered_texts: list[str] = []

    # --- per-item provenance rules -------------------------------------------
    for idx, item in enumerate(items):
        loc = f"proof_inventory[{item.get('id') or idx}]"
        prov = item.get("provenance")
        text = item_text(item)
        if prov not in PROVENANCE + LEGACY_VERIFIED:
            findings.append(_finding("bad_provenance", f"unknown provenance {prov!r}", loc))
            continue
        if prov in ("verified_source",) + LEGACY_VERIFIED:
            ref = item.get("source_ref") or {}
            snippet = ref.get("snippet") or text
            ref_file = ref.get("corpus_file")
            if only_brief or (ref_file and corpus.methods.get(ref_file) == "manual_brief"):
                findings.append(_finding(
                    "verified_on_manual_brief",
                    f"{text or snippet}: a manual brief can't verify proof; use operator_supplied with attestation",
                    loc,
                ))
            elif not ref and prov == "verified_source":
                findings.append(_finding("missing_source_ref", f"{text}: verified_source needs source_ref", loc))
            elif not corpus.find(snippet, scraped_only=True):
                rule = "legacy_observed_unverified" if prov in LEGACY_VERIFIED else "verified_untraced"
                findings.append(_finding(rule, f"snippet not in corpus: {snippet}", loc))
            elif prov in LEGACY_VERIFIED:
                findings.append(_finding("legacy_provenance", f"'observed' read as verified_source: {text}", loc, "info"))
        if prov == "derived_source":
            basis = item.get("derived_from") or []
            if not basis or any(b not in ids for b in basis):
                findings.append(_finding("derived_without_basis", f"{text}: derived_from must list existing proof ids", loc))
            if item.get("shippable") and re.search(r"\d", text):
                findings.append(_finding("derived_numeric", f"{text}: derived numbers can't ship; cite the verified item", loc))
        if prov == "operator_supplied" and item.get("shippable") and not is_attested(item):
            findings.append(_finding("operator_unattested", f"{text}: operator_supplied ships only with operator_attested, attested_by, attested_at", loc))
        if prov == "rival_ad_evidence" and item.get("shippable"):
            findings.append(_finding("rival_marked_shippable", f"{text}: rival ad evidence is never proof", loc))
        if prov in ("placeholder_draft", "missing") and item.get("shippable"):
            findings.append(_finding("nonshippable_marked_shippable", f"{text}: {prov} can't be shippable", loc))

        if renderable(item):
            rendered_texts.append(text)
            if item.get("class") == "testimonial":
                quote = item.get("exact_quote") or ""
                hit = corpus.find(quote)
                if not quote or not hit:
                    findings.append(_finding("quote_untraced", f"testimonial not in corpus: {quote or text}", loc))
                else:
                    name = re.split(r"[,(@]| - ", str(item.get("attribution") or ""))[0].strip()
                    fname, pos = hit
                    window = corpus.files[fname][max(0, pos - 300): pos + len(normalize(strip_quotes(quote))) + 300]
                    if not name or normalize(name) not in window:
                        findings.append(_finding("attribution_not_near_quote", f"attribution {name!r} not within 300 chars of the quote", loc))
        elif text and (len(text.split()) >= 3 or re.search(r"\d", text)):
            if normalize(strip_quotes(text)) in visible_norm:
                findings.append(_finding("nonshippable_leak", f"{prov} item appears on the page: {text}", loc))

    # --- rival angles from StealAds never reach the page -----------------------
    angles_path = page_dir / "inputs" / "stealads-angles.json"
    if angles_path.exists():
        try:
            angles = json.loads(angles_path.read_text(encoding="utf-8")).get("angles", [])
        except json.JSONDecodeError:
            angles = []
        for a in angles:
            for key in ("summary", "headline", "ad_copy"):
                t = str((a or {}).get(key) or "")
                if len(t.split()) >= 5 and normalize(t) in visible_norm:
                    findings.append(_finding("rival_leak", f"rival ad text on the page: {t}", f"inputs/stealads-angles.json[{key}]"))

    # --- quotes on the page ----------------------------------------------------
    quotes = list(page.blockquotes)
    quotes += [m.group(1) for m in QUOTED_RE.finditer(visible) if len(m.group(1).split()) >= 4]
    seen_quotes = set()
    for q in quotes:
        key = normalize(strip_quotes(q))
        if not key or key in seen_quotes:
            continue
        seen_quotes.add(key)
        if not corpus.find(q):
            findings.append(_finding("quote_untraced", f"quote not in corpus: {q}", "page text"))

    # --- numbers -----------------------------------------------------------------
    allow = (strategy.get("proof_guard") or {}).get("allow") or []
    allow_texts = []
    for entry in allow:
        if isinstance(entry, dict) and entry.get("text") and str(entry.get("reason") or "").strip():
            allow_texts.append(normalize(entry["text"]))
        else:
            findings.append(_finding("allow_without_reason", f"allow entry needs text and reason: {entry}", "strategy.proof_guard.allow"))
    claim_texts = []
    for c in (strategy.get("claims") or {}).get("allowed", []) or []:
        claim_texts.append(c.get("text", "") if isinstance(c, dict) else str(c))
    support = [normalize(t) for t in rendered_texts + claim_texts if t]

    numbers_checked = 0
    for seg in page.segments:
        if seg["step_num"]:
            continue
        text = seg["text"]
        if "©" in text:
            text = re.sub(r"\b(19|20)\d{2}\b", " ", text)
        for m in NUMBER_RE.finditer(text):
            if not re.search(r"\d", m.group(0)):
                continue
            core = normalize(number_core(m.group(0)))
            numbers_checked += 1
            if any(contains_number(a, core) for a in allow_texts):
                continue
            in_support = any(contains_number(s, core) for s in support)
            if not (in_support and corpus.has_number(core)):
                why = "not in any rendered proof item or allowed claim" if not in_support else "not in the corpus"
                findings.append(_finding("number_untraced", f"{m.group(0).strip()} ({why})", "page text"))
        for m in SPELLED_RE.finditer(text):
            phrase = normalize(m.group(0))
            numbers_checked += 1
            if any(phrase in a for a in allow_texts):
                continue
            in_support = any(phrase in s for s in support)
            if not (in_support and corpus.has_phrase(phrase)):
                why = "not in any rendered proof item or allowed claim" if not in_support else "not in the corpus"
                findings.append(_finding("number_untraced", f"{m.group(0).strip()} ({why})", "page text"))
    for extra in page.meta_text + [i.get("alt", "") for i in page.images]:
        for m in NUMBER_RE.finditer(extra):
            if not re.search(r"\d", m.group(0)):
                continue
            core = normalize(number_core(m.group(0)))
            numbers_checked += 1
            if any(contains_number(a, core) for a in allow_texts):
                continue
            if not (any(contains_number(s, core) for s in support) and corpus.has_number(core)):
                findings.append(_finding("number_untraced", f"{m.group(0).strip()} (meta/alt text)", "head meta or img alt"))

    # --- internal strings and forbidden claims ----------------------------------
    markup = re.sub(r"<(style|script)\b.*?</\1>", " ", raw_html, flags=re.S | re.I)
    for label, rx in INTERNAL_STRINGS:
        if rx.search(markup):
            findings.append(_finding("internal_string", f"page contains {label!r}", "index.html"))
    for phrase in (strategy.get("claims") or {}).get("forbidden", []) or []:
        p = normalize(phrase if isinstance(phrase, str) else phrase.get("text", ""))
        if p and p in visible_norm:
            findings.append(_finding("forbidden_claim", f"forbidden claim on the page: {phrase}", "page text"))

    # --- visual honesty -----------------------------------------------------------
    manifest_classes = _manifest_classes(page_dir)
    for img in page.images:
        src = img.get("src", "")
        cls = img.get("data-preservation-class") or manifest_classes.get(src)
        if cls == "concept_support":
            if img.get("data-illustrative") != "true":
                findings.append(_finding("concept_not_marked", f"concept image without data-illustrative: {src}", f"img[src={src}]"))
            if REAL_UI_ALT_RE.search(img.get("alt", "")):
                findings.append(_finding("concept_alt_claims_real_ui", f"alt text asserts real UI: {img.get('alt')}", f"img[src={src}]"))

    errors = [f for f in findings if f["severity"] == "error"]
    return {
        "schema": SCHEMA,
        "status": "fail" if errors else "pass",
        "checked_at": checked_at,
        "page": page_dir.name,
        "corpus_files": corpus.names,
        "corpus_methods": {k: corpus.methods[k] for k in corpus.names},
        "counts": {
            "proof_items": len(items),
            "proof_items_rendered": len(rendered_texts),
            "numbers_checked": numbers_checked,
            "quotes_checked": len(seen_quotes),
            "errors": len(errors),
        },
        "findings": findings,
    }


def _manifest_classes(page_dir: Path) -> dict[str, str]:
    path = page_dir / "visuals" / "manifest.json"
    if not path.exists():
        return {}
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    out = {}
    for shot in manifest.get("shots", []):
        local = str(shot.get("local_path") or "")
        if local:
            out[local] = shot.get("preservation_class")
            out["visuals/" + Path(local).name] = shot.get("preservation_class")
    return out
