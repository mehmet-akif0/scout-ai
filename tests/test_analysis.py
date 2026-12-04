"""Competitors, market sizing, traction, consistency checks and the richer memo. No network."""
import pytest

from scoutai import automation, brief, checks, db, market, repo, research, traction
from scoutai.providers import DemoProvider, ProviderResult


@pytest.fixture
def conn():
    return db.connect(":memory:")


@pytest.fixture
def sid(conn):
    return repo.create_startup(conn, {"name": "Acme", "one_liner": "Payroll for SMEs"})


# --- parsing and market maths ------------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("1,200", 1200), ("3.5M", 3_500_000), ("₺450", 450), ("12%", 12), ("2,5", 2.5), ("1.200.000", 1_200_000),
    ("about 40 thousand SMEs", 40_000), ("$1.2bn", 1_200_000_000), ("no number", None), ("1,234.5", 1234.5),
])
def test_parse_number(text, expected):
    assert market.parse_number(text) == expected


def test_market_size_is_computed_not_guessed(conn, sid):
    assert market.compute(market.get_inputs(conn, sid))["tam"] is None
    market.set_input(conn, sid, "customers", "120,000")
    market.set_input(conn, sid, "price", "600")
    market.set_input(conn, sid, "currency", "usd")
    size = market.compute(market.get_inputs(conn, sid))
    assert size["tam"] == 72_000_000 and size["sam"] is None and size["currency"] == "USD"
    market.set_input(conn, sid, "serviceable_pct", "40")
    market.set_input(conn, sid, "obtainable_pct", "5")
    size = market.compute(market.get_inputs(conn, sid))
    assert size["sam"] == 28_800_000 and size["som"] == pytest.approx(1_440_000)
    assert market.fmt_money(size["tam"], "USD") == "$72M"
    with pytest.raises(ValueError):
        market.set_input(conn, sid, "serviceable_pct", "140")
    with pytest.raises(ValueError):
        market.set_input(conn, sid, "customers", "lots")


def test_competitor_dedupe_fills_blanks(conn, sid):
    a = market.add_competitor(conn, sid, "Rival Inc")
    b = market.add_competitor(conn, sid, "rival", website="https://rival.example", description="Payroll too")
    assert a == b
    c = market.list_competitors(conn, sid)[0]
    assert c["website"] == "https://rival.example" and c["description"] == "Payroll too"


# --- traction --------------------------------------------------------------------------------

def test_growth_maths(conn, sid):
    for period, v in [("2026-01", 100), ("2026-02", 110), ("2026-04", 133.1)]:
        traction.add_metric(conn, sid, "MRR", period, v, unit="USD")
    sm = traction.summaries(conn, sid)["MRR"]
    assert sm["latest"]["value"] == 133.1 and sm["months"] == 3 and sm["gaps"] == 1
    assert sm["mom"] is None  # March is missing, so no month-on-month figure is invented
    assert sm["cmgr"] == pytest.approx(0.1)
    traction.add_metric(conn, sid, "MRR", "2026/3", 121)
    sm = traction.summaries(conn, sid)["MRR"]
    assert sm["mom"] == pytest.approx(0.1) and sm["gaps"] == 0
    with pytest.raises(ValueError):
        traction.add_metric(conn, sid, "MRR", "March", 1)


# --- AI competitors & market proposals -------------------------------------------------------

def test_market_research_becomes_reviewable_proposals(conn, sid):
    run_id = research.start_research(conn, sid, "market", DemoProvider())
    run = next(r for r in research.runs_for(conn, sid) if r["id"] == run_id)
    assert run["status"] == "succeeded"
    pending = research.pending_proposals(conn, sid)
    kinds = sorted(p["kind"] for p in pending)
    assert kinds == ["competitor", "competitor", "market_input"]  # unsourced price was dropped
    assert "Annual price per customer: no verifiable source" in run["notes"]
    assert market.list_competitors(conn, sid) == []  # nothing applied before review
    accepted, skipped = research.accept_all_safe(conn, sid)
    assert accepted == 3 and skipped == 0
    names = [c["name"] for c in market.list_competitors(conn, sid)]
    assert names == ["Demo Rival One", "Demo Rival Two"]
    inputs = market.get_inputs(conn, sid)
    assert inputs["customers"]["value"] == "120000" and inputs["customers"]["origin"] == "research"
    # Market research doesn't count as company research, and is reused like any other run.
    assert research.latest_success(conn, sid) is None
    with pytest.raises(research.ResearchBlocked):
        research.check_can_start(conn, sid, "market", DemoProvider())


def test_market_input_you_entered_is_protected(conn, sid):
    market.set_input(conn, sid, "customers", "90000")
    research.start_research(conn, sid, "market", DemoProvider())
    p = next(p for p in research.pending_proposals(conn, sid) if p["kind"] == "market_input")
    assert research.conflict_for(conn, p) == "verified"
    with pytest.raises(research.VerifiedConflict):
        research.accept_proposal(conn, p["id"])
    assert market.get_inputs(conn, sid)["customers"]["value"] == "90000"
    research.accept_proposal(conn, p["id"], override_verified=True)
    assert market.get_inputs(conn, sid)["customers"]["value"] == "120000"


class FiguresInRivals:
    name, model = "fake", "fake"

    def available(self):
        return True, "ok"

    def research(self, prompt, mode):
        assert mode == "market" and "Competitors the scout already has" in prompt
        return ProviderResult(data={"summary": "", "competitors": [
            {"name": "BigCo", "website": "bigco.example", "description": "Raised $40M, 5,000 clients",
             "difference": "", "claim_type": "sourced_fact", "source_urls": ["https://never-read.example"]}],
            "market_inputs": [{"input": "price", "value": 500, "description": "", "currency": "usd",
                               "claim_type": "company_reported", "source_urls": ["https://never-read.example"],
                               "evidence_quote": ""}],
            "unknowns": []}, retrieved_urls=set())


def test_unsourced_competitor_figures_and_market_numbers_are_dropped(conn, sid):
    research.start_research(conn, sid, "market", FiguresInRivals())
    pending = research.pending_proposals(conn, sid)
    assert [p["kind"] for p in pending] == ["competitor"]
    comp = pending[0]
    assert comp["claim_type"] == "ai_interpretation" and comp["payload"]["description"] is None
    assert comp["payload"]["website"] is None  # not a full link


# --- consistency checks ----------------------------------------------------------------------

def test_checks_find_conflicts_and_gaps(conn, sid):
    found = checks.run_checks(conn, sid)
    assert {f["level"] for f in found} == {"gap"}
    repo.update_startup(conn, sid, {"customers": "5,000 SMEs"}, origin="research", claim_type="company_reported",
                        verified=False)
    traction.add_metric(conn, sid, "Paying customers", "2026-05", 1200)
    found = checks.run_checks(conn, sid)
    assert found[0]["level"] == "conflict" and "5,000 SMEs" in found[0]["text"]
    assert any("company-reported only" in f["text"] for f in found)
    assert any("without a document" in f["text"] for f in found)
    # Revenue larger than the serviceable market.
    market.set_input(conn, sid, "customers", "100")
    market.set_input(conn, sid, "price", "1000")
    market.set_input(conn, sid, "serviceable_pct", "50")
    traction.add_metric(conn, sid, "MRR", "2026-05", 10_000)
    assert any("larger than the serviceable market" in f["text"] for f in checks.run_checks(conn, sid))


# --- brief, memo, comparison -------------------------------------------------------------------

def _rich(conn, sid):
    market.set_input(conn, sid, "customer_label", "SMEs in Turkey")
    market.set_input(conn, sid, "customers", "120000", claim_type="sourced_fact",
                     source_url="https://stats.example/smes", origin="manual")
    market.set_input(conn, sid, "price", "600")
    market.set_input(conn, sid, "serviceable_pct", "40")
    market.add_competitor(conn, sid, "Rival", description="Payroll for enterprises", difference="Acme is self-serve",
                          claim_type="company_reported", source_url="https://rival.example")
    traction.add_metric(conn, sid, "MRR", "2026-01", 10_000, "USD", source_url="https://acme.example/deck")
    traction.add_metric(conn, sid, "MRR", "2026-02", 12_000, "USD", source_url="https://acme.example/deck")


def test_brief_has_market_competition_traction(conn, sid):
    _rich(conn, sid)
    text = brief.generate_brief(conn, sid)
    for heading in ("## Market", "## Competition", "## Traction"):
        assert heading in text
    assert "TAM $72M" in text and "SAM $28.8M" in text
    assert "**Rival**" in text and "+20.0% MoM" in text
    assert "https://stats.example/smes" in text


def test_memo_context_includes_analysis_and_numbers_match(conn, sid):
    _rich(conn, sid)
    prompt, sources, _ = automation.memo_context(conn, sid)
    assert "Computed result: TAM $72M, SAM $28.8M" in prompt
    assert "- Rival: Payroll for enterprises" in prompt
    assert "+20.0% month on month" in prompt
    assert "https://rival.example" in sources
    memo, warnings = automation.check_memo("TAM is $72M and SAM $28.8M; MRR grew 20.0% to 12,000 [1].", prompt,
                                           len(sources))
    assert warnings == []


def test_compare_has_new_rows(conn, sid):
    _rich(conn, sid)
    other = repo.create_startup(conn, {"name": "Beta"})
    table = brief.compare(conn, [sid, other])
    assert table["Acme"]["Market size"].startswith("TAM $72M")
    assert table["Acme"]["Competitors"] == "Rival"
    assert table["Beta"]["Market size"] == "Unknown"
    assert "conflict" in table["Beta"]["Consistency checks"]
