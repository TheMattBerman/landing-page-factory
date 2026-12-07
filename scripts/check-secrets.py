#!/usr/bin/env python3
"""Secret guard: fail if tracked or staged content contains a real-looking key.

Stdlib only (no ripgrep). Scans the working-tree content of every tracked file
plus the staged blob of every staged file. Prints file:line and the kind of
secret, never the secret itself. Exit 0 clean, 1 secret found, 2 not a git repo.

Placeholders pass: empty values, your_key_here, xxx, changeme, example, <...>,
${VAR}/$VAR references and values shorter than 8 characters. A line containing
`lpf-secret-scan: allow` is skipped (use sparingly, e.g. for documented test
fixtures).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

KEY_NAMES = ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_AI_API_KEY", "GOOGLE_API_KEY", "FIRECRAWL_API_KEY",
             "BLOOM_API_KEY", "ANTHROPIC_API_KEY", "FAL_KEY", "STEALADS_API_KEY")
TOKEN_PATTERNS = [
    ("Bloom key", re.compile(r"\bbloom_sk_[A-Za-z0-9]{8,}")),
    ("Firecrawl key", re.compile(r"\bfc-[A-Za-z0-9]{24,}\b")),
    ("OpenAI project key", re.compile(r"\bsk-proj-[A-Za-z0-9_-]{20,}")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9]{32,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
]
ASSIGN_RE = re.compile(
    r"^\s*(?:export\s+)?(?P<name>" + "|".join(KEY_NAMES) + r")\s*[:=]\s*(?P<value>[^\s#]*)")
PLACEHOLDER_RE = re.compile(
    r"^(?:|your[_-]?key[_-]?here|your[_-].*|xxx+|changeme|example|placeholder|redacted|dummy|test|none|null"
    r"|<[^>]*>|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?(?::-[^}]*\})?|\.\.\.|\*+)$", re.I)
ALLOW_PRAGMA = "lpf-secret-scan: allow"


def git(root: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True).stdout


def scan_text(label: str, text: str) -> list[str]:
    hits = []
    for num, line in enumerate(text.splitlines(), 1):
        if ALLOW_PRAGMA in line:
            continue
        for kind, rx in TOKEN_PATTERNS:
            if rx.search(line):
                hits.append(f"{label}:{num}: {kind}")
                break
        else:
            m = ASSIGN_RE.match(line)
            if m:
                # Code like f(KEY="x")) or KEY: 'x', counts only the quoted value.
                value = m.group("value").rstrip(");,]}").strip("'\"")
                if not PLACEHOLDER_RE.match(value) and len(value) >= 8:
                    hits.append(f"{label}:{num}: {m.group('name')} assigned a real-looking value")
    return hits


def decode(data: bytes) -> str | None:
    if b"\x00" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    args = ap.parse_args(argv)
    root = Path(args.root)
    try:
        top = Path(git(root, "rev-parse", "--show-toplevel").decode().strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("Secret guard: not a git repository (or git missing).", file=sys.stderr)
        return 2
    hits: list[str] = []
    tracked = [p for p in git(top, "ls-files", "-z").decode("utf-8", "replace").split("\0") if p]
    for rel in tracked:
        path = top / rel
        if path.is_file() and not path.is_symlink():
            text = decode(path.read_bytes())
            if text is not None:
                hits.extend(scan_text(rel, text))
    staged = [p for p in git(top, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
              .decode("utf-8", "replace").split("\0") if p]
    for rel in staged:
        try:
            text = decode(git(top, "show", f":{rel}"))
        except subprocess.CalledProcessError:
            continue
        if text is not None:
            hits.extend(f"{h} (staged)" for h in scan_text(rel, text))
    hits = sorted(set(hits))
    if hits:
        print("Secret guard failed:", file=sys.stderr)
        for h in hits:
            print(f"  - {h}", file=sys.stderr)
        return 1
    print(f"Secret guard passed ({len(set(tracked) | set(staged))} files scanned).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
