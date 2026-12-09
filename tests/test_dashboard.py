"""The research dashboard: structured findings, deterministic metrics and the profile page.

All companies and numbers here are invented test fixtures (".example" domains); none is real data.
"""

import pytest

from scoutai import db, funding, intel, repo, research, traction
from scoutai.providers import DemoProvider, ProviderResult
from tests.test_ui import SpyProvider, env, page  # noqa: F401  (fixture re-used)


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.migrate(c)
    return c


def _cards(conn, sid):
    s = repo.get_startup(conn, sid)
    return {c["label"]: c for c in intel.metric_cards(conn, s, repo.field_meta(conn, sid))}


# --- structured research output ----------------------------------------------------------------

class StructuredProvider:
    name, model = "fixture", "fixture"

    def __init__(self, data, urls):
        self.data, self.urls = data, urls

    def available(self):
        return True, "ok"

    def research(self, prompt, mode):
        return ProviderResult(data=self.data, retrieved_urls=set(self.urls))


BASE = {"summary": "fixture", "fields": [], "founders": [], "signals": [], "unknowns": [], "open_questions": []}


def test_metrics_need_source_period_and_currency(conn):
    sid = repo.create_startup(conn, {"name": "Fixture Co"})
    src = "https://fixture.example/press"
    data = dict(BASE, metrics=[
        {"metric": "arr", "label": "", "value": 1200000, "unit": "USD", "period": "2025-12",
         "claim_type": "company_reported", "source_urls": [src], "evidence_quote": "ARR of $1.2M"},
        {"metric": "arr", "label": "", "value": 900000, "unit": "USD", "period": "2025-06",
         "claim_type": "ai_interpretation", "source_urls": [], "evidence_quote": ""},          # AI estimate
        {"metric": "revenue", "label": "", "value": 5, "unit": "million", "period": "2025",
         "claim_type": "sourced_fact", "source_urls": [src], "evidence_quote": "q"},           # no currency
        {"metric": "users", "label": "", "value": 4000, "unit": "users", "period": "last year",
         "claim_type": "sourced_fact", "source_urls": [src], "evidence_quote": "q"},           # vague period
        {"metric": "users", "label": "", "value": 3000, "unit": "users", "period": "2025-Q4",
         "claim_type": "sourced_fact", "source_urls": ["https://not-retrieved.example"], "evidence_quote": "q"},
    ], funding_rounds=[
        {"round": "Seed", "date": "2024-05", "amount": None, "currency": "", "investors": ["Fund (fixture)"],
         "claim_type": "sourced_fact", "source_urls": [src], "evidence_quote": "undisclosed seed"},
    ], events=[], risks=[
        {"risk": "Customer concentration", "basis": "Top client is 60% of revenue", "question": "Top-3 share?",
         "claim_type": "ai_interpretation", "source_urls": [], },
    ])
    research.start_research(conn, sid, "deep", StructuredProvider(data, [src]))
    pending = research.pending_proposals(conn, sid)
    metrics = [p for p in pending if p["kind"] == "metric"]
    assert [(p["payload"]["metric"], p["payload"]["period"]) for p in metrics] == [("ARR", "2025-12")]
    rounds = [p for p in pending if p["kind"] == "funding_round"]
    assert len(rounds) == 1 and rounds[0]["payload"]["amount"] is None
    risk = next(p for p in pending if p["kind"] == "risk")
    assert risk["claim_type"] == "ai_interpretation"
    assert not risk["payload"].get("basis")  # an unsourced basis with a number is removed, not shown as fact

    for p in pending:
        research.accept_proposal(conn, p["id"])
    cards = _cards(conn, sid)
    assert cards["Revenue / ARR"]["value"] == "$1.2M" and cards["Revenue / ARR"]["source"] == src
    assert cards["Growth"]["missing"]  # one point: no trend
    assert cards["Total raised"]["missing"] or "undisclosed" in cards["Total raised"]["sub"].lower()
    assert funding.list_rounds(conn, sid)[0]["amount"] is None  # undisclosed stays undisclosed, not 0


def test_demo_research_fills_the_dashboard(conn):
    sid = repo.create_startup(conn, {"name": "Demo Target (fixture)", "website": "https://target.example"})
    research.start_research(conn, sid, "deep", DemoProvider())
    for p in research.pending_proposals(conn, sid):
        if not research.conflict_for(conn, p):
            research.accept_proposal(conn, p["id"])
    cards = _cards(conn, sid)
    assert not cards["Revenue / ARR"]["missing"]
    assert not cards["Growth"]["missing"]       # two comparable ARR points
    assert cards["Total raised"]["value"] == "$3M"
    s = repo.get_startup(conn, sid)
    assert intel.timeline(conn, s, repo.field_meta(conn, sid))


# --- deterministic numbers ---------------------------------------------------------------------

def test_no_trend_across_mixed_periods(conn):
    sid = repo.create_startup(conn, {"name": "Fixture Co"})
    traction.add_metric(conn, sid, "Revenue", "2024", 1000000, "USD", "company_reported")
    traction.add_metric(conn, sid, "Revenue", "2025-Q1", 300000, "USD", "company_reported")
    sm = traction.summaries(conn, sid)["Revenue"]
    assert sm["points"] == 1 and len(sm["excluded"]) == 1
    assert _cards(conn, sid)["Growth"]["missing"]

    traction.add_metric(conn, sid, "Revenue", "2025", 1500000, "USD", "company_reported")
    sm = traction.summaries(conn, sid)["Revenue"]
    assert sm["points"] == 2 and sm["pop"] == pytest.approx(0.5)


def test_period_parsing():
    assert traction.normalize_any_period("Q3 2025") == ("2025-Q3", "quarter")
    assert traction.normalize_any_period("2025") == ("2025", "year")
    assert traction.normalize_any_period("2025-03-14")[0] == "2025-03"
    with pytest.raises(ValueError):
        traction.normalize_any_period("recently")


def test_funding_totals_never_mix_currencies(conn):
    sid = repo.create_startup(conn, {"name": "Fixture Co"})
    funding.add_round(conn, sid, "Seed", "2024", 1000000, "USD")
    funding.add_round(conn, sid, "Grant", "2024-06", 200000, "EUR")
    funding.add_round(conn, sid, "Pre-seed", "2023", None, None)
    assert funding.disclosed_totals(funding.list_rounds(conn, sid)) == {"USD": 1000000, "EUR": 200000}
    with pytest.raises(ValueError):
        funding.add_round(conn, sid, "Series A", "2025", 0, "USD")
    with pytest.raises(ValueError):
        funding.add_round(conn, sid, "Series A", "2025", 5000000, None)


def test_empty_record_has_explanations_not_zeros(conn):
    sid = repo.create_startup(conn, {"name": "Bare Co"})
    for card in _cards(conn, sid).values():
        assert card["missing"] and card["value"] is None and card["sub"]


# --- compatibility -----------------------------------------------------------------------------

def test_v4_database_upgrades_and_keeps_data(tmp_path):
    path = tmp_path / "old.db"
    c = db.connect(path)
    sid = repo.create_startup(c, {"name": "Old Co", "one_liner": "Kept"})
    repo.add_evidence(c, sid, "risk", "Old risk", "user_note")
    # Turn it back into a v4 database: no new tables or columns.
    c.execute("DROP TABLE funding_rounds")
    c.execute("DROP TABLE timeline_events")
    for table, cols in db.EXTRA_COLUMNS.items():
        for col in cols:
            c.execute(f"ALTER TABLE {table} DROP COLUMN {col}")
    c.execute("PRAGMA user_version = 4")
    c.commit()
    c.close()

    c = db.connect(path)
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert repo.get_startup(c, sid)["one_liner"] == "Kept"
    risk = repo.list_evidence(c, sid, "risk")[0]
    assert risk["text"] == "Old risk" and risk["basis"] is None
    assert funding.list_rounds(c, sid) == []


# --- profile page --------------------------------------------------------------------------------

def test_profile_full_and_incomplete_records_render(env, monkeypatch):  # noqa: F811
    from ui.common import seed_public_demo
    seed_public_demo(env)
    full = repo.list_startups(env, search="Lumen")[0]["id"]
    bare = repo.list_startups(env, search="Harbor")[0]["id"]
    at = page("profile", monkeypatch, id=str(full))
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "$29.4K" in html and "Total raised" in html
    at = page("profile", monkeypatch, id=str(bare))
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "No sourced revenue figure yet" in html
    assert SpyProvider.calls == 0


def test_header_research_runs_once_and_keeps_profile(env, monkeypatch):  # noqa: F811
    sid = repo.create_startup(env, {"name": "Acme", "one_liner": "Kept on screen"})
    at = page("profile", monkeypatch, id=str(sid))
    start = next(b for b in at.button if b.key == f"head_{sid}_run")
    start.click().run()
    assert not at.exception, at.exception
    assert SpyProvider.calls == 1
    assert any("finished" in s.value for s in at.success)
    at.run()
    at.run()
    assert SpyProvider.calls == 1  # reruns and tab switches never start research again


def test_failed_research_keeps_profile_and_shows_error(env, monkeypatch):  # noqa: F811
    class Failing(SpyProvider):
        def research(self, prompt, mode):
            raise RuntimeError("upstream timeout (fixture)")

    import ui.research_controls
    monkeypatch.setattr(ui.research_controls, "default_provider", lambda: Failing())
    monkeypatch.setattr("ui.profile.default_provider", lambda: Failing())
    sid = repo.create_startup(env, {"name": "Acme", "one_liner": "Still here"})
    at = page("profile", monkeypatch, id=str(sid))
    next(b for b in at.button if b.key == f"head_{sid}_run").click().run()
    assert not at.exception, at.exception
    assert any("failed" in e.value for e in at.error)
    assert repo.get_startup(env, sid)["one_liner"] == "Still here"
