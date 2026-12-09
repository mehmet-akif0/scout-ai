"""Page smoke tests with Streamlit's AppTest, plus the key guarantee: rendering and
reruns never start paid research; only the Start button does, once."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from scoutai import db, pipeline, repo, research
from scoutai.providers import ProviderResult

HARNESS = str(Path(__file__).with_name("page_harness.py"))


class SpyProvider:
    name = "spy"
    model = "spy"
    calls = 0

    def available(self):
        return True, "ok"

    def research(self, prompt, mode):
        SpyProvider.calls += 1
        return ProviderResult(data={"summary": "s", "fields": [
            {"field": "product", "value": "Payroll API", "claim_type": "company_reported",
             "source_urls": ["https://acme.example"], "evidence_quote": "q"}],
            "founders": [], "signals": [], "unknowns": [], "open_questions": []},
            retrieved_urls={"https://acme.example"})


@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / "ui.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", path)
    SpyProvider.calls = 0
    import ui.profile
    monkeypatch.setattr(ui.profile, "default_provider", lambda: SpyProvider())
    import ui.research_controls
    monkeypatch.setattr(ui.research_controls, "default_provider", lambda: SpyProvider())
    conn = db.connect(path)
    return conn


def page(name, monkeypatch, **query):
    monkeypatch.setenv("SCOUTAI_TEST_PAGE", name)
    at = AppTest.from_file(HARNESS, default_timeout=30)
    for k, v in query.items():
        at.query_params[k] = v
    return at.run()


@pytest.mark.parametrize("name", ["home", "companies", "profile", "collections", "compare", "data", "settings"])
def test_pages_render_empty(env, monkeypatch, name):
    at = page(name, monkeypatch)
    assert not at.exception, at.exception


@pytest.mark.parametrize("name", ["home", "companies", "collections", "compare", "data", "settings"])
def test_pages_render_with_data(env, monkeypatch, name):
    a = repo.create_startup(env, {"name": "Acme", "sector": "Fintech"})
    b = repo.create_startup(env, {"name": "Beta"})
    pipeline.set_next_action(env, a, "Call", "2020-01-01")
    cid = repo.create_collection(env, "Research This Week")
    repo.add_to_collection(env, cid, [a, b])
    at = page(name, monkeypatch)
    assert not at.exception, at.exception


def test_home_shows_overdue_action(env, monkeypatch):
    a = repo.create_startup(env, {"name": "Acme"})
    pipeline.set_next_action(env, a, "Send follow-up", "2020-01-01")
    at = page("home", monkeypatch)
    assert any("Send follow-up" in m.value for m in at.markdown)
    assert any("Overdue" in m.value for m in at.markdown)


def test_profile_renders_and_reruns_without_research(env, monkeypatch):
    sid = repo.create_startup(env, {"name": "Acme", "website": "acme.example"})
    at = page("profile", monkeypatch, id=str(sid))
    assert not at.exception, at.exception
    at.run()
    at.run()
    assert SpyProvider.calls == 0
    assert research.runs_for(env, sid) == []

    start = next(b for b in at.button if b.label.startswith("Start quick"))
    start.click().run()
    assert not at.exception, at.exception
    assert SpyProvider.calls == 1
    at.run()  # plain rerun after the click must not repeat the request
    assert SpyProvider.calls == 1
    start = next(b for b in at.button if b.label.startswith("Start quick"))
    assert start.disabled  # recent results exist; needs explicit "run again anyway"

    # The proposal is waiting for review, not applied.
    assert repo.get_startup(env, sid)["product"] is None
    accept = next(b for b in at.button if b.label == "Accept")
    accept.click().run()
    assert repo.get_startup(env, sid)["product"] == "Payroll API"


def test_profile_status_change_records_history(env, monkeypatch):
    sid = repo.create_startup(env, {"name": "Acme"})
    at = page("profile", monkeypatch, id=str(sid))
    at.selectbox(key=f"status_{sid}").set_value("Shortlisted").run()
    assert not at.exception, at.exception
    assert repo.get_startup(env, sid)["status"] == "Shortlisted"
    assert pipeline.status_history(env, sid)[0]["to_status"] == "Shortlisted"


def test_profile_without_key_explains_and_disables(env, monkeypatch):
    import ui.profile
    from scoutai.providers import AnthropicProvider
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(ui.profile, "default_provider", lambda: AnthropicProvider())
    import ui.research_controls
    monkeypatch.setattr(ui.research_controls, "default_provider", lambda: AnthropicProvider())
    sid = repo.create_startup(env, {"name": "Acme"})
    at = page("profile", monkeypatch, id=str(sid))
    assert not at.exception
    assert any("No Anthropic API key" in i.value for i in at.info)
    assert next(b for b in at.button if b.label.startswith("Start quick")).disabled


def test_profile_with_market_and_traction_data(env, monkeypatch):
    from scoutai import market, traction
    sid = repo.create_startup(env, {"name": "Acme", "customers": "9,000"})
    market.set_input(env, sid, "customers", "120000")
    market.set_input(env, sid, "price", "600")
    market.add_competitor(env, sid, "Rival", description="Payroll", claim_type="company_reported",
                          source_url="https://rival.example")
    traction.add_metric(env, sid, "Paying customers", "2026-01", 800)
    traction.add_metric(env, sid, "Paying customers", "2026-02", 1000)
    at = page("profile", monkeypatch, id=str(sid))
    assert not at.exception, at.exception
    assert any("TAM $72M" in c.value for c in at.caption)  # market size computed, shown as text and chart
    assert any(m.label == "Paying customers" for m in at.metric)
    assert any("Conflict" in m.value and "9,000" in m.value for m in at.markdown)  # profile vs traction data


def test_market_research_button_runs_once(env, monkeypatch):
    sid = repo.create_startup(env, {"name": "Acme"})
    at = page("profile", monkeypatch, id=str(sid))
    start = next(b for b in at.button if b.label.startswith("Start competitors"))
    start.click().run()
    assert not at.exception, at.exception
    assert SpyProvider.calls == 1
    at.run()
    assert SpyProvider.calls == 1
    assert next(b for b in at.button if b.label.startswith("Start competitors")).disabled
