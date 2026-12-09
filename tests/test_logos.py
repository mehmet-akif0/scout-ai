"""Logo lookup: guarded fetching, caching per domain, and initials as the fallback. No network."""
import base64

import pytest

from scoutai import db, logos, repo
from ui.common import company_cards, hero_profile

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 200).decode()


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.migrate(c)
    return c


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://169.254.169.254/latest", "http://10.0.0.5",
                                 "file:///etc/passwd", "ftp://example.com", "http://localhost:8501"])
def test_private_and_non_web_addresses_are_refused(url):
    with pytest.raises(logos.UnsafeURL):
        logos._check_host(url)


def test_only_real_images_are_accepted():
    assert logos._image_type(b"\x89PNG\r\n\x1a\nxxxx", "") == "image/png"
    assert logos._image_type(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "") == "image/svg+xml"
    assert logos._image_type(b"<html>not found</html>", "image/png") is None


def test_logo_is_looked_up_once_per_domain(conn):
    sid = repo.create_startup(conn, {"name": "Loom Games", "website": "loomgames.example"})
    calls = []

    def finder(site):
        calls.append(site)
        return PNG
    s = repo.get_startup(conn, sid)
    assert logos.ensure_logo(conn, s, finder) == PNG
    assert logos.ensure_logo(conn, s, finder) == PNG
    assert len(calls) == 1
    repo.update_startup(conn, sid, {"website": "https://other.example"})
    logos.ensure_logo(conn, repo.get_startup(conn, sid), finder)
    assert len(calls) == 2  # new website -> new lookup


def test_failed_lookup_is_not_retried_on_every_view(conn):
    sid = repo.create_startup(conn, {"name": "No Logo Co", "website": "nologo.example"})
    calls = []
    s = repo.get_startup(conn, sid)
    logos.ensure_logo(conn, s, lambda site: calls.append(site))
    logos.ensure_logo(conn, s, lambda site: calls.append(site))
    assert len(calls) == 1 and logos.get_logos(conn) == {}


def test_logo_replaces_initials_only_when_present():
    s = {"id": 1, "name": "Loom Games", "uid": "x"}
    assert ">LG<" in hero_profile(s, []) and "<img" not in hero_profile(s, [])
    assert 'src="data:image/png' in hero_profile(s, [], PNG) and ">LG<" not in hero_profile(s, [], PNG)
    assert "<img" not in hero_profile(s, [], 'data:image/png" onerror="x')  # never trusted blindly
    assert "card-logo-img" in company_cards([s], logos={1: PNG})
    assert "card-initials" in company_cards([s])


def test_failure_reason_is_recorded(conn):
    sid = repo.create_startup(conn, {"name": "Down Co", "website": "down.example"})
    logos.ensure_logo(conn, repo.get_startup(conn, sid), lambda site: (None, "homepage: timed out"))
    st = logos.status(conn, sid)
    assert not st["found"] and st["note"] == "homepage: timed out"
    logos.clear_logo(conn, sid)
    assert logos.needs_lookup(conn, repo.get_startup(conn, sid))
