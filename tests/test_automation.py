"""Link import, batch research and AI memo. No network: page fetches and providers are fakes."""
import pytest

from scoutai import automation, brief, db, repo, research
from scoutai.providers import ProviderError, ProviderResult

HTML = """<html><head><title>Acme Pay – Payroll for SMEs | Home</title>
<meta property="og:site_name" content="Acme Pay">
<meta name="description" content="Payroll and benefits for small businesses in Turkey.">
</head><body>hi</body></html>"""


@pytest.fixture
def conn():
    return db.connect(":memory:")


def fetch_ok(url):
    return {**automation.parse_meta(HTML), "final_url": url}


def fetch_fail(url):
    raise TimeoutError("slow")


# --- link import ---------------------------------------------------------------

def test_parse_meta_and_name():
    meta = automation.parse_meta(HTML)
    assert meta["site_name"] == "Acme Pay"
    assert meta["description"].startswith("Payroll and benefits")
    name, from_page = automation.guess_name({"title": "Home | Getir - Groceries in minutes"}, "https://getir.com")
    assert name == "Getir" and from_page
    assert automation.guess_name({}, "https://www.useinsider.com") == ("Useinsider", False)


def test_create_from_link_fills_basics_and_labels_them(conn):
    res = automation.create_from_link(conn, "acmepay.com.tr", fetcher=fetch_ok)
    s = repo.get_startup(conn, res["id"])
    assert res["created"] and s["name"] == "Acme Pay" and s["website"] == "https://acmepay.com.tr"
    assert s["one_liner"].startswith("Payroll and benefits")
    meta = repo.field_meta(conn, res["id"])
    assert meta["one_liner"]["claim_type"] == "company_reported" and meta["one_liner"]["verified"] == 0
    assert [x["url"] for x in repo.list_sources(conn, res["id"])] == ["https://acmepay.com.tr"]


def test_create_from_link_reuses_existing_record(conn):
    first = automation.create_from_link(conn, "https://acmepay.com.tr", fetcher=fetch_ok)
    again = automation.create_from_link(conn, "https://www.acmepay.com.tr/about", fetcher=fetch_ok)
    assert not again["created"] and again["id"] == first["id"]
    assert len(repo.list_startups(conn)) == 1


def test_create_from_link_survives_unreachable_page(conn):
    res = automation.create_from_link(conn, "https://nowhere-startup.io", fetcher=fetch_fail)
    assert res["created"] and "Couldn't read" in res["note"]
    assert repo.get_startup(conn, res["id"])["name"] == "Nowhere-startup"
    with pytest.raises(ValueError):
        automation.create_from_link(conn, "not a link", fetcher=fetch_ok)


def test_ai_can_replace_placeholder_name_without_override(conn):
    res = automation.create_from_link(conn, "https://nowhere-startup.io", fetcher=fetch_fail)
    research.start_research(conn, res["id"], "link", NameProvider())
    accepted, skipped = research.accept_all_safe(conn, res["id"])
    assert skipped == 0 and repo.get_startup(conn, res["id"])["name"] == "Nowhere Labs"


class NameProvider:
    name, model = "fake", "fake"

    def available(self):
        return True, "ok"

    def research(self, prompt, mode):
        assert "web_fetch" in prompt  # link mode asks the model to read the site first
        return ProviderResult(data={"summary": "", "fields": [
            {"field": "name", "value": "Nowhere Labs", "claim_type": "company_reported",
             "source_urls": ["https://nowhere-startup.io"], "evidence_quote": ""}],
            "founders": [], "signals": [], "unknowns": [], "open_questions": []},
            retrieved_urls={"https://nowhere-startup.io"})


# --- batch ------------------------------------------------------------------------

class CountingProvider:
    name, model = "fake", "fake"

    def __init__(self, fail=False, key=True):
        self.calls, self.fail, self.key = 0, fail, key

    def available(self):
        return (True, "ok") if self.key else (False, "No Anthropic API key found.")

    def research(self, prompt, mode):
        self.calls += 1
        if self.fail:
            raise ProviderError("Anthropic API error (500). Try again later.")
        return ProviderResult(data={"summary": "", "fields": [
            {"field": "sector", "value": "Fintech", "claim_type": "ai_interpretation", "source_urls": [],
             "evidence_quote": ""}], "founders": [], "signals": [], "unknowns": [], "open_questions": []},
            retrieved_urls=set())


def test_batch_respects_limit_and_skips_recent(conn):
    ids = [repo.create_startup(conn, {"name": f"Co {i}"}) for i in range(5)]
    p = CountingProvider()
    research.start_research(conn, ids[0], "quick", p)
    plan = automation.plan_batch(conn, ids, "quick", p)
    assert [x["run"] for x in plan] == [False, True, True, True, True]
    out = automation.run_batch(conn, ids, "quick", p, limit=2)
    assert p.calls == 3 and out["succeeded"] == 2 and out["proposals"] == 2
    # Running the same batch again only picks up the two not yet researched.
    automation.run_batch(conn, ids, "quick", p, limit=10)
    assert p.calls == 5
    automation.run_batch(conn, ids, "quick", p, limit=10)
    assert p.calls == 5  # nothing left; no duplicate paid calls
    assert repo.get_startup(conn, ids[1])["sector"] is None  # still proposals, not applied


def test_batch_stops_after_repeated_failures(conn):
    ids = [repo.create_startup(conn, {"name": f"Co {i}"}) for i in range(6)]
    p = CountingProvider(fail=True)
    out = automation.run_batch(conn, ids, "quick", p, limit=6)
    assert p.calls == 3 and out["failed"] == 3 and out["stopped"]


def test_batch_without_key_runs_nothing(conn):
    ids = [repo.create_startup(conn, {"name": "A"})]
    p = CountingProvider(key=False)
    out = automation.run_batch(conn, ids, "quick", p)
    assert p.calls == 0 and out["planned"] == 0


# --- AI memo ----------------------------------------------------------------------

class MemoProvider:
    name, model = "fake", "fake"

    def __init__(self, memo):
        self.memo, self.calls, self.prompts = memo, 0, []

    def available(self):
        return True, "ok"

    def write_memo(self, prompt):
        self.calls += 1
        self.prompts.append(prompt)
        return ProviderResult(data={"memo": self.memo}, input_tokens=100, output_tokens=50, model="fake")


def _company(conn):
    sid = repo.create_startup(conn, {"name": "Acme", "one_liner": "Payroll for SMEs"})
    repo.update_startup(conn, sid, {"traction": "1,200 paying SMEs"}, origin="research",
                        claim_type="company_reported", source_url="https://acme.example/about", verified=False)
    return sid


def test_memo_context_numbers_sources_and_labels(conn):
    sid = _company(conn)
    prompt, sources, h = automation.memo_context(conn, sid)
    assert sources == ["https://acme.example/about"]
    assert "Traction: 1,200 paying SMEs (company-reported) [1]" in prompt
    assert "[1] https://acme.example/about" in prompt


def test_memo_flags_invented_figures_and_bad_citations(conn):
    sid = _company(conn)
    p = MemoProvider("## What does the company do?\nPayroll for SMEs; it reports 1,200 paying SMEs [1]. "
                     "It raised $5M [3] and grows 40% monthly.")
    automation.generate_memo(conn, sid, p)
    content = brief.get_brief(conn, sid)["content"]
    assert "[3]" not in content and "[1]" in content
    assert "$5M" in content.split("Check before sharing")[1] and "40%" in content.split("Check before sharing")[1]
    assert "1,200" not in content.split("Check before sharing")[1]
    assert "1. https://acme.example/about" in content
    run = automation.latest_memo_run(conn, sid)
    assert run["status"] == "succeeded"
    # Memo runs don't count as company research.
    assert research.latest_success(conn, sid) is None


def test_memo_not_repeated_when_profile_unchanged(conn):
    sid = _company(conn)
    p = MemoProvider("## What does the company do?\nPayroll for SMEs [1].")
    automation.generate_memo(conn, sid, p)
    with pytest.raises(research.ResearchBlocked) as e:
        automation.generate_memo(conn, sid, p)
    assert e.value.kind == "recent" and p.calls == 1
    repo.add_evidence(conn, sid, "risk", "Crowded market")
    automation.generate_memo(conn, sid, p)  # profile changed → allowed
    assert p.calls == 2
    automation.generate_memo(conn, sid, p, force=True)
    assert p.calls == 3


def test_memo_failure_keeps_existing_brief(conn):
    sid = _company(conn)
    brief.save_brief(conn, sid, "my edited brief")

    class Failing(MemoProvider):
        def write_memo(self, prompt):
            raise ProviderError("Anthropic API error (529). Try again later.")

    automation.generate_memo(conn, sid, Failing(""))
    assert brief.get_brief(conn, sid)["content"] == "my edited brief"
    assert automation.latest_memo_run(conn, sid)["status"] == "failed"
