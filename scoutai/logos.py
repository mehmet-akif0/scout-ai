"""Company logos fetched from the company's own website, stored once in the database.

The logo is looked up server-side the first time a profile with a website is shown (or right after the
website changes), and saved as a small data URI so pages never hot-link third-party images. When nothing
usable is found the initials tile stays; the lookup is not retried until the website changes or a week
has passed.

Anyone can type a website on the public demo, so fetching is guarded: http(s) only, public IP addresses
only (checked again on every redirect), a short timeout and a size cap.
"""
from __future__ import annotations

import base64
import ipaddress
import re
import socket
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from html.parser import HTMLParser

from . import repo
from .db import now_iso

TIMEOUT = 5
MAX_PAGE = 400_000
MAX_IMAGE = 300_000
RETRY_AFTER = timedelta(days=1)
UA = "Mozilla/5.0 (compatible; ScoutAI logo lookup)"
GOOGLE_FAVICONS = "https://www.google.com/s2/favicons?domain={domain}&sz=128"

# Magic bytes -> mime type. Only raster formats and SVG (shown in <img>, where SVG scripts never run).
SIGNATURES = [(b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"),
              (b"\x00\x00\x01\x00", "image/x-icon"), (b"RIFF", "image/webp")]


class UnsafeURL(ValueError):
    pass


def _check_host(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeURL(url)
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror as e:
        raise UnsafeURL(url) from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            raise UnsafeURL(url)


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_host(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SafeRedirects)


def _get(url: str, limit: int) -> tuple[bytes, str, str]:
    """Body (at most `limit` bytes, else error), content type and final URL."""
    _check_host(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with _opener.open(req, timeout=TIMEOUT) as r:
        body = r.read(limit + 1)
        if len(body) > limit:
            raise ValueError("too large")
        return body, (r.headers.get("Content-Type") or "").split(";")[0].strip().lower(), r.geturl()


def _image_type(body: bytes, declared: str) -> str | None:
    for magic, mime in SIGNATURES:
        if body.startswith(magic):
            if mime == "image/webp" and body[8:12] != b"WEBP":
                continue
            return mime
    head = body[:500].lstrip().lower()
    if declared == "image/svg+xml" or head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
        return "image/svg+xml"
    return None


class _IconLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.icons: list[tuple[int, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag != "link":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        rel = a.get("rel", "").lower().split()
        if not a.get("href") or not ({"icon", "apple-touch-icon", "apple-touch-icon-precomposed"} & set(rel)):
            return
        size = 0
        for m in re.finditer(r"(\d+)x\d+", a.get("sizes", "")):
            size = max(size, int(m.group(1)))
        if "apple-touch-icon" in rel or "apple-touch-icon-precomposed" in rel:
            size = size or 180
        if a.get("type") == "image/svg+xml" or a["href"].lower().split("?")[0].endswith(".svg"):
            size = max(size, 256)
        self.icons.append((size or 16, a["href"]))


def _candidates(site: str, notes: list[str] | None = None) -> list[str]:
    """Icon URLs from the homepage, best first, then the Google favicon service as a fallback."""
    out = []
    notes = notes if notes is not None else []
    try:
        page, ctype, final = _get(site, MAX_PAGE)
        if "html" in ctype or page[:200].lstrip().lower().startswith((b"<!doctype", b"<html")):
            parser = _IconLinks()
            parser.feed(page.decode("utf-8", "replace"))
            for size, href in sorted(parser.icons, key=lambda x: -x[0]):
                if size >= 48:
                    out.append(urllib.parse.urljoin(final, href))
    except Exception as e:  # noqa: BLE001 - an unreachable site just means no logo from it
        notes.append(f"homepage: {_reason(e)}")
    domain = repo.domain_of(site)
    if domain:
        out.append(GOOGLE_FAVICONS.format(domain=urllib.parse.quote(domain)))
    return list(dict.fromkeys(out))


def _reason(e: Exception) -> str:
    if isinstance(e, UnsafeURL):
        return "address not allowed (not a public web address)"
    return f"{type(e).__name__}: {e}"[:160]


def lookup(website: str) -> tuple[str | None, str]:
    """(data URI or None, short note on what happened)."""
    site = website.strip()
    if "://" not in site:
        site = "https://" + site
    notes: list[str] = []
    for url in _candidates(site, notes):
        label = "favicon service" if url.startswith("https://www.google.com/s2/") else "icon"
        try:
            body, ctype, _ = _get(url, MAX_IMAGE)
        except Exception as e:  # noqa: BLE001 - try the next candidate (404 from Google means no icon)
            notes.append(f"{label}: {_reason(e)}")
            continue
        mime = _image_type(body, ctype)
        if mime and len(body) >= 100:
            return f"data:{mime};base64,{base64.b64encode(body).decode('ascii')}", f"found ({label})"
        notes.append(f"{label}: not an image")
    return None, "; ".join(notes) or "no icon found"


def find_logo(website: str) -> str | None:
    """A data URI for the company's logo, or None if nothing usable was found."""
    return lookup(website)[0]


# --- storage -------------------------------------------------------------------------------------

def get_logos(conn, ids=None) -> dict[int, str]:
    sql = "SELECT startup_id, data_uri FROM logos WHERE data_uri IS NOT NULL"
    return {r[0]: r[1] for r in conn.execute(sql)} if ids is None else {
        r[0]: r[1] for r in conn.execute(sql) if r[0] in set(ids)}


def needs_lookup(conn, s: dict) -> bool:
    domain = repo.domain_of(s.get("website"))
    if not domain:
        return False
    row = conn.execute("SELECT domain, data_uri, checked_at FROM logos WHERE startup_id=?", (s["id"],)).fetchone()
    if not row or row["domain"] != domain:
        return True
    if row["data_uri"]:
        return False
    try:
        return datetime.fromisoformat(row["checked_at"]) < datetime.now() - RETRY_AFTER
    except (TypeError, ValueError):
        return True


def ensure_logo(conn, s: dict, finder=None) -> str | None:
    """Look the logo up if needed and return it (or None). Never raises."""
    domain = repo.domain_of(s.get("website"))
    if not domain:
        conn.execute("DELETE FROM logos WHERE startup_id=?", (s["id"],))
        conn.commit()
        return None
    if needs_lookup(conn, s):
        try:
            found = (finder or lookup)(s["website"])
            data, note = found if isinstance(found, tuple) else (found, "found" if found else "no icon found")
        except Exception as e:  # noqa: BLE001
            data, note = None, _reason(e)
        with conn:
            conn.execute("INSERT INTO logos (startup_id, domain, data_uri, checked_at, note) VALUES (?,?,?,?,?) "
                         "ON CONFLICT(startup_id) DO UPDATE SET domain=excluded.domain, "
                         "data_uri=excluded.data_uri, checked_at=excluded.checked_at, note=excluded.note",
                         (s["id"], domain, data, now_iso(), note))
        return data
    row = conn.execute("SELECT data_uri FROM logos WHERE startup_id=?", (s["id"],)).fetchone()
    return row["data_uri"] if row else None


def status(conn, startup_id: int) -> dict | None:
    row = conn.execute("SELECT domain, data_uri IS NOT NULL AS found, checked_at, note FROM logos "
                       "WHERE startup_id=?", (startup_id,)).fetchone()
    return dict(row) if row else None


def clear_logo(conn, startup_id: int) -> None:
    """Forget the logo so it is looked up again (or not shown, if the lookup finds nothing)."""
    with conn:
        conn.execute("DELETE FROM logos WHERE startup_id=?", (startup_id,))
