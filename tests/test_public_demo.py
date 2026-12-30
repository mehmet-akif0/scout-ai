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


def test_public_demo_uses_only_a_key_handed_in_for_the_session(monkeypatch):
    monkeypatch.setenv("SCOUTAI_PUBLIC_DEMO", "1")
    monkeypatch.delenv("SCOUTAI_DEMO_PROVIDER", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    p = providers.default_provider(api_key="sk-ant-session-key-not-real-000")
    assert isinstance(p, providers.AnthropicProvider)
    assert p.available() == (True, "ok")


@pytest.fixture
def demo_ui(tmp_path, monkeypatch):
    from scoutai import db as dbmod
    monkeypatch.setattr(dbmod, "DEFAULT_DB_PATH", tmp_path / "demo.db")
    monkeypatch.setenv("SCOUTAI_PUBLIC_DEMO", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-owner-key-not-real-0000")
    monkeypatch.setenv("SCOUTAI_ACCESS_CODE", "open-sesame")
    monkeypatch.delenv("SCOUTAI_DEMO_PROVIDER", raising=False)
    import ui.common
    ui.common._prepare_database.clear()

    def script():
        import streamlit as st
        from ui import common
        common.ai_access_sidebar()
        st.write("provider=" + common.default_provider().name)

    from streamlit.testing.v1 import AppTest
    return AppTest.from_function(script, default_timeout=30)


def _provider_name(at):
    return next(m.value for m in at.markdown if m.value.startswith("provider="))


def test_access_code_unlocks_owner_key_only_for_this_session(demo_ui):
    at = demo_ui.run()
    assert _provider_name(at) == "provider=demo"
    at.text_input(key="ai_code").input("wrong")
    next(b for b in at.button if b.label == "Unlock").click().run()
    assert _provider_name(at) == "provider=demo" and at.error
    at.text_input(key="ai_code").input("open-sesame")
    next(b for b in at.button if b.label == "Unlock").click().run()
    assert _provider_name(at) == "provider=anthropic"
    assert at.session_state["ai_unlocked"] is True
    next(b for b in at.button if b.label == "Turn off live AI").click().run()
    assert _provider_name(at) == "provider=demo"


def test_visitor_can_bring_their_own_key(demo_ui):
    at = demo_ui.run()
    at.text_input(key="ai_key_input").input("not-a-key")
    next(b for b in at.button if b.label == "Use my key").click().run()
    assert _provider_name(at) == "provider=demo"
    at.text_input(key="ai_key_input").input("sk-ant-visitor-key-not-real-000")
    next(b for b in at.button if b.label == "Use my key").click().run()
    assert _provider_name(at) == "provider=anthropic"


def test_seed_public_demo_fills_every_feature():
    from ui.common import seed_public_demo
    conn = db.connect(":memory:")
    seed_public_demo(conn)
    rows = repo.list_startups(conn)
    samples = [s["name"] for s in rows if "(sample)" in s["name"]]
    examples = sorted(s["name"] for s in rows if "example" in (s.get("tags") or ""))
    assert len(samples) == 6 and sorted(examples) == ["Boby.ai", "Flai", "HAPTOS Technology", "Ironloop", "Mazed AI", "Replenit"] and len(rows) == 12
    lumen = repo.list_startups(conn, search="Lumen Ledger")[0]["id"]
    assert market.compute(market.get_inputs(conn, lumen))["tam"] == 168_000_000
    assert traction.summaries(conn, lumen)["MRR"]["points"] == 6
    assert len(market.list_competitors(conn, lumen)) == 2


@pytest.mark.parametrize("url", ["http://127.0.0.1:8501/", "http://localhost/", "http://10.0.0.5/",
                                 "http://169.254.169.254/latest/meta-data/", "file:///etc/passwd"])
def test_link_preview_refuses_private_addresses(url):
    with pytest.raises(ValueError):
        automation.fetch_page_meta(url)
