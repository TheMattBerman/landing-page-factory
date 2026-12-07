"""The only HTTP helper the kit's adapters use (stdlib urllib).

When LPF_OFFLINE=1, any request to a host other than localhost raises
OfflineError before a socket opens, and the attempt is appended to
$LPF_OFFLINE_LOG (if set) so the eval harness can assert it never happened.
Optional downloads should call `allowed(url)` first and skip quietly.
"""

from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
from urllib.parse import urlparse

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
USER_AGENT = "landing-page-factory/2.0 (+https://github.com/TheMattBerman/landing-page-factory)"


class OfflineError(RuntimeError):
    pass


class HttpError(RuntimeError):
    def __init__(self, kind: str, detail: str, status: int | None = None, body: bytes = b""):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail
        self.status = status
        self.body = body


def offline() -> bool:
    return os.environ.get("LPF_OFFLINE", "") not in ("", "0", "false", "no")


def is_local(url: str) -> bool:
    return (urlparse(url).hostname or "").lower() in LOCAL_HOSTS


def allowed(url: str) -> bool:
    return is_local(url) or not offline()


def guard(url: str) -> None:
    scheme = urlparse(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise HttpError("bad_url", f"refusing non-HTTP URL {url!r}")
    if not allowed(url):
        log = os.environ.get("LPF_OFFLINE_LOG")
        if log:
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(url + "\n")
        raise OfflineError(f"LPF_OFFLINE=1 blocks non-localhost request to {urlparse(url).hostname}")


def default_timeout(fallback: float) -> float:
    try:
        return float(os.environ.get("LPF_HTTP_TIMEOUT", "") or fallback)
    except ValueError:
        return fallback


def request(method: str, url: str, *, headers: dict | None = None, body: bytes | None = None,
            timeout: float = 60.0, max_bytes: int = 64 * 1024 * 1024) -> tuple[int, dict, bytes]:
    """Return (status, headers, body). Raises HttpError for HTTP >= 400, network errors and timeouts."""
    guard(url)
    hdrs = {"User-Agent": USER_AGENT}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=body, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=default_timeout(timeout)) as resp:
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise HttpError("too_large", f"response over {max_bytes} bytes", resp.status)
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, data
    except urllib.error.HTTPError as exc:
        try:
            payload = exc.read()
        except Exception:
            payload = b""
        raise HttpError("http_error", f"HTTP {exc.code}", exc.code, payload) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise HttpError("timeout", str(exc.reason)) from exc
        raise HttpError("network_error", str(exc.reason)) from exc
    except (socket.timeout, TimeoutError) as exc:
        raise HttpError("timeout", str(exc)) from exc


def request_json(method: str, url: str, *, payload=None, headers: dict | None = None, timeout: float = 60.0):
    hdrs = {"Accept": "application/json"}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    hdrs.update(headers or {})
    status, resp_headers, data = request(method, url, headers=hdrs, body=body, timeout=timeout)
    try:
        return status, json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HttpError("invalid_json", f"response was not JSON (first bytes: {data[:80]!r})", status, data) from exc


def error_detail(exc: HttpError) -> str:
    """Best-effort readable message from an error body (JSON or text)."""
    if not exc.body:
        return exc.detail
    try:
        data = json.loads(exc.body.decode("utf-8"))
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                return str(err.get("message") or err)
            return str(err or data.get("message") or data)[:500]
    except Exception:
        pass
    return exc.body[:300].decode("utf-8", errors="replace")
