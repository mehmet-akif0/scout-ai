"""Corporate VC lens, deal math, memo templates and IC prep. No network or paid calls."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from scoutai import automation, brief, cvc, db, funding, repo, returns, templates
from scoutai.providers import DemoProvider, ProviderResult

HARNESS = str(Path(__file__).with_name("page_harness.py"))


@pytest.fixture
def conn():
    return db.connect(":memory:")


def _ironloop(conn):
    sid = repo.create_startup(conn, {
        "name": "Ironloop", "sector": "Industrial cybersecurity",
        "one_liner": "OT security and compliance software that runs inside the plant",
        "description": "Monitors PLC and SCADA networks in manufacturing plants and refineries for drift and threats, "
                       "on-prem or air-gapped, and produces compliance evidence."})
    funding.add_round(conn, sid, "Seed", "2026", investors="Red Glass Ventures, MCJ Collective")
    return sid


# --- deal math ----------------------------------------------------------------------------

def test_returns_math():
    r = returns.compute({"check": 500_000, "post_money": 30_000_000, "dilution_pct": 50, "years": 6,
                         "exit_base": 600_000_000})
    assert r["entry_ownership"] == pytest.approx(1 / 60)
    assert r["exit_ownership"] == pytest.approx(1 / 120)
    sc = r["scenarios"][0]
    assert sc["proceeds"] == pytest.approx(5_000_000) and sc["moic"] == pytest.approx(10)
    assert sc["irr"] == pytest.approx(10 ** (1 / 6) - 1)
    assert r["exit_for_10x"] == pytest.approx(600_000_000)


def test_returns_missing_inputs_reported_not_guessed():
    r = returns.compute({"check": 500_000})
    assert r["entry_ownership"] is None and returns.FIELDS["post_money"] in r["missing"]


def test_returns_saved_and_validated(conn):
    sid = _ironloop(conn)
    returns.save_terms(conn, sid, {"check": 500000, "post_money": 30e6, "exit_base": 6e8})
    assert returns.get_terms(conn, sid)["check"] == 500000
    with pytest.raises(ValueError):
        returns.save_terms(conn, sid, {"dilution_pct": 120})
    lines = "\n".join(returns.context_lines(conn, sid))
    assert "(est.)" in lines and "MOIC 10.0x" in lines


# --- corporate lens -----------------------------------------------------------------------

def test_lens_off_by_default(conn):
    sid = _ironloop(conn)
    assert cvc.evaluate(conn, sid) is None and cvc.context_lines(conn, sid) == []


def test_borusan_lens_finds_pilot_neighbours_and_coinvestor(conn):
    sid = _ironloop(conn)
    cvc.save_lens(conn, cvc.BORUSAN_PRESET)
    fit = cvc.evaluate(conn, sid)
    top = fit["units"][0]
    assert top["name"] == "Borusan Pipe" and "SCADA" in top["hits"]
    assert any(n["name"] == "Archimetis" for n in fit["neighbours"])
    assert [c["name"] for c in fit["coinvestors"]] == ["MCJ"]
    prompt, _, _ = automation.memo_context(conn, sid)
    assert "Corporate fit for Borusan Ventures" in prompt and "MCJ" in prompt


def test_thin_record_is_unknown_not_a_poor_fit(conn):
    sid = repo.create_startup(conn, {"name": "Stealth Co"})
    cvc.save_lens(conn, cvc.BORUSAN_PRESET)
    fit = cvc.evaluate(conn, sid)
    assert not fit["enough"] and {u["result"] for u in fit["units"]} == {"unknown"}


def test_keywords_match_word_starts_only(conn):
    sid = repo.create_startup(conn, {"name": "X", "description": "We maintain portal software for manufacturing "
                                                                  "plants and care homes near two ports " * 2})
    lens = {"name": "F", "parent": "P", "units": [{"name": "U", "keywords": ["port"]}]}
    hits = lambda kws: (lens["units"][0].update(keywords=kws), cvc.evaluate(conn, sid, lens)["units"][0]["hits"])[1]
    assert hits(["port"]) == ["ports"]          # short keywords match whole words only, not "portal"
    assert hits(["car"]) == []                  # not inside "care"
    assert hits(["ai"]) == []                   # not inside "maintain"
    assert hits(["manufactur"]) == ["manufacturing"]  # stems show the word they matched


def test_lens_requires_units(conn):
    with pytest.raises(ValueError):
        cvc.save_lens(conn, {"name": "F", "units": []})


# --- memo templates -----------------------------------------------------------------------

class Recorder:
    name, model = "fake", "fake"

    def __init__(self, memo):
        self.memo, self.systems, self.prompts = memo, [], []

    def available(self):
        return True, "ok"

    def write_memo(self, prompt, system=None):
        self.systems.append(system)
        self.prompts.append(prompt)
        return ProviderResult(data={"memo": self.memo}, model="fake")


CASE = """## Situational overview
- Ironloop sells OT security software [1].
## Recommendations
- **Invest:**
  - ✔ Fits the industrial thesis
VERDICT: Market | green | Growing [market]
- Plants are adding monitoring [1]."""


def test_case_study_template_formats_verdicts(conn):
    sid = _ironloop(conn)
    repo.update_startup(conn, sid, {"product": "OT monitoring"}, origin="research", claim_type="company_reported",
                        source_url="https://ironloop.example", verified=False)
    templates.set_choice(conn, "case_study")
    p = Recorder(CASE)
    automation.generate_memo(conn, sid, p)
    assert "VERDICT:" in p.systems[0]
    content = brief.get_brief(conn, sid)["content"]
    assert "**Market:** :green[**Growing (market)**]" in content
    assert "VC case study format" in content
    assert ":green[" not in templates.plain(content) and "**Growing (market)**" in templates.plain(content)


def test_switching_template_allows_a_new_memo(conn):
    sid = _ironloop(conn)
    p = Recorder("## What does the company do?\nOT security.")
    automation.generate_memo(conn, sid, p)
    assert p.systems == [None]  # standard template keeps the original call
    templates.set_choice(conn, "case_study")
    automation.generate_memo(conn, sid, p)  # not blocked as "unchanged"
    assert len(p.systems) == 2


def test_custom_sample_is_sent_as_format_only(conn):
    sid = _ironloop(conn)
    templates.set_custom(conn, "Situational overview:\n- Acme raised $9M\nMarket: Strong")
    templates.set_choice(conn, "custom")
    p = Recorder("Situational overview:\n- OT security [1]")
    automation.generate_memo(conn, sid, p)
    assert "<sample_memo>" in p.prompts[0] and "structure" in p.systems[0]
    assert templates.learned_sections("Situational overview:\n## Market\nExit Valuation Analysis:") == [
        "Situational overview", "Market", "Exit Valuation Analysis"]


def test_custom_without_sample_falls_back_to_standard(conn):
    templates.set_choice(conn, "custom")
    assert templates.build(conn)[0] is None


# --- IC prep ------------------------------------------------------------------------------

def test_ic_questions_parsed_and_stored(conn):
    sid = _ironloop(conn)
    cvc.save_lens(conn, cvc.BORUSAN_PRESET)
    p = Recorder("Q: Why now?\nA: Plants connect OT to IT [1].\nQ: Who buys it?\nA: Not in the record yet: map acquirers.")
    automation.generate_ic(conn, sid, p)
    run = automation.latest_ic(conn, sid)
    assert run["status"] == "succeeded" and len(run["questions"]) == 2
    assert "Borusan Ventures" in p.systems[0] and "Borusan Group" in p.systems[0]


def test_ic_unreadable_output_fails_cleanly(conn):
    sid = _ironloop(conn)
    automation.generate_ic(conn, sid, Recorder("no questions here"))
    assert automation.latest_ic(conn, sid)["status"] == "failed"


def test_demo_provider_supports_new_flows(conn):
    sid = _ironloop(conn)
    templates.set_choice(conn, "case_study")
    automation.generate_memo(conn, sid, DemoProvider())
    assert ":orange[" in brief.get_brief(conn, sid)["content"]
    automation.generate_ic(conn, sid, DemoProvider())
    assert len(automation.latest_ic(conn, sid)["questions"]) == 5


# --- pages --------------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / "ui.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", path)
    monkeypatch.setenv("SCOUTAI_DEMO_PROVIDER", "1")
    return db.connect(path)


def page(name, monkeypatch, **query):
    monkeypatch.setenv("SCOUTAI_TEST_PAGE", name)
    at = AppTest.from_file(HARNESS, default_timeout=30)
    for k, v in query.items():
        at.query_params[k] = v
    return at.run()


def test_profile_with_lens_memo_and_ic_renders(env, monkeypatch):
    sid = _ironloop(env)
    at = page("profile", monkeypatch, id=str(sid))
    assert not at.exception, at.exception
    at.button(key=f"lens_preset_{sid}").click().run()
    assert not at.exception, at.exception
    assert cvc.get_lens(env)["name"] == "Borusan Ventures"
    assert any("Borusan Pipe" in m.value for m in at.markdown)
    returns.save_terms(env, sid, {"check": 5e5, "post_money": 3e7, "exit_base": 6e8})
    templates.set_choice(env, "case_study")
    automation.generate_memo(env, sid, DemoProvider())
    automation.generate_ic(env, sid, DemoProvider())
    at = page("profile", monkeypatch, id=str(sid))
    assert not at.exception, at.exception
    assert any("IC prep" in m.value for m in at.markdown)


def test_settings_lens_editor_renders(env, monkeypatch):
    cvc.save_lens(env, cvc.BORUSAN_PRESET)
    at = page("settings", monkeypatch)
    assert not at.exception, at.exception
    assert any("Corporate VC lens" in m.value for m in at.markdown)


def test_examples_load_once_with_everything(conn):
    from scoutai import examples, market
    ids = examples.load(conn)
    assert set(ids) == {"Flai", "Ironloop", "HAPTOS Technology"}
    assert examples.load(conn) == ids and len(repo.list_startups(conn)) == 3
    for sid in ids.values():
        assert ":green[" in brief.get_brief(conn, sid)["content"]
        assert len(automation.latest_ic(conn, sid)["questions"]) == 5
        assert returns.compute(returns.get_terms(conn, sid))["scenarios"]
        assert repo.list_founders(conn, sid) and market.list_competitors(conn, sid)
    assert cvc.evaluate(conn, ids["Ironloop"])["neighbours"][0]["name"] == "Archimetis"
    assert cvc.evaluate(conn, ids["HAPTOS Technology"])["neighbours"][0]["name"] == "Lute"
    flai = cvc.evaluate(conn, ids["Flai"])
    assert flai["units"][0]["name"] == "Borusan Otomotiv"
    assert [c["name"] for c in flai["coinvestors"]] == ["Base10 Partners"]  # no pairing that points back at Flai


def test_example_deals_load_from_settings_and_render(env, monkeypatch):
    at = page("settings", monkeypatch)
    at.button(key="load_examples").click().run()
    assert not at.exception, at.exception
    from scoutai import examples
    assert examples.loaded(env)
    for s in repo.list_startups(env):
        at = page("profile", monkeypatch, id=str(s["id"]))
        assert not at.exception, (s["name"], at.exception)


# --- memo PDF ----------------------------------------------------------------------------

def test_memo_pdf_reads_like_a_plain_memo(conn):
    from datetime import date
    from scoutai import examples, memo_pdf
    ids = examples.load(conn)
    content = brief.get_brief(conn, ids["Ironloop"])["content"]
    pdf = memo_pdf.build_pdf(content, "Ironloop", "Borusan Ventures", "Mehmet Akif Alpay", date(2026, 12, 18))
    assert pdf.startswith(b"%PDF") and len(pdf) > 5_000
    import io
    PdfReader = pytest.importorskip("pypdf").PdfReader
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
    assert "Borusan Ventures Investment Committee" in text and "Mehmet Akif Alpay" in text
    assert "December 18, 2026" in text and "Market." in text and "Türkiye" in text
    assert ":green[" not in text and "VERDICT" not in text and "✔" not in text


def test_memo_pdf_handles_any_brief(conn):
    from scoutai import memo_pdf
    sid = _ironloop(conn)
    brief.save_brief(conn, sid, brief.generate_brief(conn, sid), generated=True)
    assert memo_pdf.build_pdf(brief.get_brief(conn, sid)["content"], "Ironloop").startswith(b"%PDF")
    assert memo_pdf.build_pdf("", "Empty").startswith(b"%PDF")


def test_memo_prompts_ask_for_a_human_voice(conn):
    templates.set_choice(conn, "case_study")
    system = templates.build(conn)[0]
    assert "Why I like it" in system and "em dashes" in system and "✔" not in system.split("Writing style")[0]
    from scoutai import examples
    for ex in examples.EXAMPLES:
        assert "✔" not in ex["memo"] and "✘" not in ex["memo"] and " — " not in ex["memo"]
