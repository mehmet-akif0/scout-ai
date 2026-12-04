"""Public demo mode: never a real provider, fictional data, and link previews only read public sites."""
import pytest

from scoutai import automation, db, market, providers, repo, traction


def test_public_demo_never_uses_a_real_key(monkeypatch):
    monkeypatch.setenv("SCOUTAI_PUBLIC_DEMO", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-real")
    monkeypatch.delenv("SCOUTAI_DEMO_PROVIDER", raising=False)
    assert isinstance(providers.default_provider(), providers.DemoProvider)
    monkeypatch.delenv("SCOUTAI_PUBLIC_DEMO")
    assert isinstance(providers.default_provider(), providers.AnthropicProvider)


def test_seed_public_demo_fills_every_feature():
    from ui.common import seed_public_demo
    conn = db.connect(":memory:")
    seed_public_demo(conn)
    names = [s["name"] for s in repo.list_startups(conn)]
    assert len(names) == 6 and all("(sample)" in n for n in names)
    lumen = repo.list_startups(conn, search="Lumen Ledger")[0]["id"]
    assert market.compute(market.get_inputs(conn, lumen))["tam"] == 168_000_000
    assert traction.summaries(conn, lumen)["MRR"]["points"] == 6
    assert len(market.list_competitors(conn, lumen)) == 2


@pytest.mark.parametrize("url", ["http://127.0.0.1:8501/", "http://localhost/", "http://10.0.0.5/",
                                 "http://169.254.169.254/latest/meta-data/", "file:///etc/passwd"])
def test_link_preview_refuses_private_addresses(url):
    with pytest.raises(ValueError):
        automation.fetch_page_meta(url)
