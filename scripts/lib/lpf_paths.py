"""Shared paths, .env parsing and small helpers for every Landing Page Factory script.

Workspace resolution (never inside an installed skill folder, because a
reinstall runs `rsync --delete` over it):

1. $LPF_WORKSPACE when set.
2. $PWD/workspace when the current directory is outside the kit.
3. <repo>/workspace when running from inside a dev clone (it has .git).
4. ~/landing-page-factory/workspace when running from inside an installed copy.

Brand artifacts live in workspace/brands/<brand-slug>/; page packages in
workspace/pages/<page>/. The legacy single-slot workspace/brand/ is still read,
with a deprecation notice.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[2]
LIB_DIR = Path(__file__).resolve().parent
SAFE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$")


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def workspace_dir(create: bool = False) -> Path:
    env = os.environ.get("LPF_WORKSPACE")
    if env:
        ws = Path(env).expanduser().resolve()
    else:
        cwd = Path.cwd().resolve()
        if not _inside(cwd, REPO_ROOT):
            ws = cwd / "workspace"
        elif (REPO_ROOT / ".git").exists():
            ws = REPO_ROOT / "workspace"
        else:
            ws = Path.home() / "landing-page-factory" / "workspace"
    if create:
        ws.mkdir(parents=True, exist_ok=True)
    return ws


def memory_dir() -> Path:
    return workspace_dir().parent / "memory"


def pages_dir() -> Path:
    return workspace_dir() / "pages"


def brands_dir() -> Path:
    return workspace_dir() / "brands"


def page_dir(page_name: str) -> Path:
    check_safe_name(page_name, "page name")
    return pages_dir() / page_name


def brand_dir(slug: str) -> Path:
    check_safe_name(slug, "brand slug")
    return brands_dir() / slug


def legacy_brand_dir() -> Path:
    return workspace_dir() / "brand"


def check_safe_name(value: str, label: str = "name") -> str:
    if not SAFE_NAME_RE.match(value or ""):
        raise ValueError(f"invalid {label} {value!r}: use lowercase letters, digits, '.', '_' or '-' (max 81 chars)")
    return value


def slugify(value: str) -> str:
    value = (value or "").strip().lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return re.sub(r"-{2,}", "-", value).strip("-")


def hostname(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def brand_slug_from_url(url: str) -> str:
    slug = slugify(hostname(url).replace(".", "-"))
    return slug or "brand"


def load_json(path: Path, default=None):
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def dump_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=value lines. Never executes anything (no `source`)."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        values[key] = value
    return values


def env_files() -> list[Path]:
    files = []
    if os.environ.get("LPF_ENV_FILE"):
        files.append(Path(os.environ["LPF_ENV_FILE"]).expanduser())
    files.append(Path.cwd() / ".env")
    files.append(REPO_ROOT / ".env")
    seen, out = set(), []
    for f in files:
        key = str(f.resolve()) if f.exists() else str(f)
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def load_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Return os.environ (or `base`) plus values from .env files. Real env wins."""
    env = dict(os.environ if base is None else base)
    for f in env_files():
        for key, value in parse_env_file(f).items():
            if value and not env.get(key):
                env[key] = value
    return env


def getenv(key: str, default: str = "") -> str:
    return load_env().get(key, default) or default


def build_date() -> str:
    """Deterministic build date: SOURCE_DATE_EPOCH if set, else today (UTC)."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch and epoch.isdigit():
        return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime("%Y-%m-%d")
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_brand_dir(page: Path, strategy: dict | None = None, explicit: str | Path | None = None) -> Path | None:
    """Find the brand artifacts for a page.

    Order: explicit --brand-dir, <page>/brand (self-contained packages such as
    examples), workspace/brands/<strategy.brand_slug>, then the legacy
    workspace/brand/ slot (with a deprecation notice).
    """
    if explicit:
        return Path(explicit).resolve()
    local = page / "brand"
    if local.is_dir():
        return local.resolve()
    slug = (strategy or {}).get("brand_slug")
    if slug and SAFE_NAME_RE.match(slug):
        candidate = brands_dir() / slug
        if candidate.is_dir():
            return candidate
    legacy = legacy_brand_dir()
    if legacy.is_dir() and (legacy / "extract.json").exists():
        print(
            "notice: reading legacy workspace/brand/; move it to workspace/brands/<slug>/ "
            "and set strategy.brand_slug (the single brand slot is deprecated).",
            file=sys.stderr,
        )
        return legacy
    if slug and SAFE_NAME_RE.match(slug):
        return brands_dir() / slug
    return None
