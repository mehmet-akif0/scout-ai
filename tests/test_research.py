"""Research execution controls and review. No network: providers are fakes, and
the Anthropic provider is driven by a fake client shaped like SDK responses."""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from scoutai import db, providers, repo, research
from scoutai.providers import AnthropicProvider, ProviderError, ProviderResult

SRC = "https://news.example/acme-seed"


class FakeProvider:
    name = "fake"
    model = "fake-model"

    def __init__(self, data=None, exc=None, partial=False, retrieved=None):
        self.calls = 0
        self.prompts = []
        self.data = data if data is not None else {
            "summary": "ok",
            "fields": [
                {"field": "total_raised", "value": "$2M", "claim_type": "sourced_fact", "source_urls": [SRC],
                 "evidence_quote": "raised $2M"},
                {"field": "revenue", "value": "$500k ARR", "claim_type": "ai_interpretation", "source_urls": [],
                 "evidence_quote": ""},
                {"field": "customers", "value": "40 customers", "claim_type": "sourced_fact",
                 "source_urls": ["https://invented.example/x"], "evidence_quote": ""},
                {"field": "sector", "value": "Fintech", "claim_type": "ai_interpretation", "source_urls": [],
                 "evidence_quote": ""},
            ],
            "founders": [{"name": "Zeynep Arslan", "role": "CEO", "education": "MIT PhD", "experience": "ex-Google",
                          "profile_url": "", "claim_type": "sourced_fact", "source_urls": []}],
            "signals": [{"kind": "risk", "text": "Crowded market", "claim_type": "ai_interpretation",
                         "source_urls": []}],
            "unknowns": ["revenue"],
            "open_questions": ["Who pays?"],
        }
        self.exc = exc
        self.partial = partial
        self.retrieved = retrieved if retrieved is not None else {SRC}

    def available(self):
        return True, "ok"

    def research(self, prompt, mode):
        self.calls += 1
        self.prompts.append(prompt)
        if self.exc:
            raise self.exc
        return ProviderResult(data=self.data, retrieved_urls=self.retrieved, partial=self.partial,
                              input_tokens=1000, output_tokens=200, web_searches=2, model=self.model)


class NoKeyProvider(FakeProvider):
    def available(self):
        return False, "No Anthropic API key found."


@pytest.fixture
def conn():
    return db.connect(":memory:")


@pytest.fixture
def sid(conn):
    return repo.create_startup(conn, {"name": "Acme", "website": "acme.io", "sector": "Payments"})


def test_missing_credentials_blocks_without_creating_run(conn, sid):
    p = NoKeyProvider()
    with pytest.raises(research.ResearchBlocked) as e:
        research.start_research(conn, sid, "quick", p)
    assert e.value.kind == "credentials" and p.calls == 0
    assert research.runs_for(conn, sid) == []


def test_validation_drops_unsourced_and_invented_facts(conn, sid):
    p = FakeProvider()
    run_id = research.start_research(conn, sid, "quick", p)
    run = research.runs_for(conn, sid)[0]
    assert run["id"] == run_id and run["status"] == "succeeded" and run["web_searches"] == 2
    props = research.pending_proposals(conn, sid)
    fields = {x["field"]: x for x in props if x["kind"] == "field"}
    assert set(fields) == {"total_raised", "sector"}  # revenue (AI estimate) + customers (unretrieved URL) dropped
    assert fields["total_raised"]["source_urls"] == [SRC]
    assert fields["sector"]["claim_type"] == "ai_interpretation"
    founder = next(x for x in props if x["kind"] == "founder")
    assert founder["payload"]["education"] is None and founder["payload"]["experience"] is None
    dropped = run["notes"]
    assert "Revenue" in dropped and "Customers" in dropped
    # Nothing was written to the record yet.
    s = repo.get_startup(conn, sid)
    assert s["total_raised"] is None and s["sector"] == "Payments"


def test_duplicate_and_recent_runs_are_blocked(conn, sid):
    p = FakeProvider()
    research.start_research(conn, sid, "quick", p)
    with pytest.raises(research.ResearchBlocked) as e:
        research.start_research(conn, sid, "quick", p)
    assert e.value.kind == "recent" and p.calls == 1
    # A recent deep run also satisfies a quick scan; but quick does not satisfy deep.
    research.start_research(conn, sid, "deep", p)
    assert p.calls == 2
    research.start_research(conn, sid, "quick", p, force=True)
    assert p.calls == 3


def test_in_progress_run_blocks_second_request(conn, sid):
    conn.execute("INSERT INTO research_runs (startup_id, mode, provider, status, started_at) VALUES (?,?,?,?,?)",
                 (sid, "quick", "fake", "running", db.now_iso()))
    conn.commit()
    p = FakeProvider()
    with pytest.raises(research.ResearchBlocked) as e:
        research.start_research(conn, sid, "deep", p, force=True)
    assert e.value.kind == "in_progress" and p.calls == 0


def test_interrupted_runs_are_marked_and_unblock(conn, sid):
    old = (datetime.now() - timedelta(hours=1)).replace(microsecond=0).isoformat(sep=" ")
    conn.execute("INSERT INTO research_runs (startup_id, mode, provider, status, started_at) VALUES (?,?,?,?,?)",
                 (sid, "quick", "fake", "running", old))
    conn.commit()
    assert research.mark_stale_runs(conn) == 1
    assert research.runs_for(conn, sid)[0]["status"] == "interrupted"
    research.start_research(conn, sid, "quick", FakeProvider())


def test_provider_failure_is_recorded_and_redacted(conn, sid, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-123456789")
    p = FakeProvider(exc=ProviderError("bad key sk-ant-secret-123456789"))
    research.start_research(conn, sid, "quick", p)
    run = research.runs_for(conn, sid)[0]
    assert run["status"] == "failed" and "sk-ant" not in run["error"] and "[redacted]" in run["error"]
    assert research.pending_proposals(conn, sid) == []
    # A failure does not count as recent research: retry is allowed.
    research.start_research(conn, sid, "quick", FakeProvider())


def test_unexpected_exception_does_not_leak(conn, sid):
    research.start_research(conn, sid, "quick", FakeProvider(exc=RuntimeError("Authorization: Bearer xyz")))
    run = research.runs_for(conn, sid)[0]
    assert run["status"] == "failed" and "xyz" not in run["error"]


def test_partial_results_are_flagged(conn, sid):
    research.start_research(conn, sid, "deep", FakeProvider(partial=True))
    assert research.runs_for(conn, sid)[0]["status"] == "partial"
    assert research.pending_proposals(conn, sid)


def test_accept_reject_and_verified_protection(conn, sid):
    research.start_research(conn, sid, "quick", FakeProvider())
    props = {p["field"]: p for p in research.pending_proposals(conn, sid) if p["kind"] == "field"}
    # 'sector' was entered manually → verified → protected.
    assert research.conflict_for(conn, props["sector"]) == "verified"
    with pytest.raises(research.VerifiedConflict):
        research.accept_proposal(conn, props["sector"]["id"])
    assert repo.get_startup(conn, sid)["sector"] == "Payments"

    research.accept_proposal(conn, props["total_raised"]["id"])
    s = repo.get_startup(conn, sid)
    assert s["total_raised"] == "$2M"
    meta = repo.field_meta(conn, sid)["total_raised"]
    assert meta["origin"] == "research" and meta["verified"] == 0 and meta["source_url"] == SRC
    assert SRC in [x["url"] for x in repo.list_sources(conn, sid)]
    with pytest.raises(ValueError):
        research.accept_proposal(conn, props["total_raised"]["id"])

    research.reject_proposal(conn, props["sector"]["id"])
    accepted, skipped = research.accept_all_safe(conn, sid)
    assert accepted == 3 and skipped == 0  # founder, risk, question
    assert repo.list_founders(conn, sid)[0]["name"] == "Zeynep Arslan"
    assert repo.list_evidence(conn, sid, "question")[0]["text"] == "Who pays?"

    research.accept_proposal  # explicit override path:
    research.start_research(conn, sid, "deep", FakeProvider())
    sector = next(p for p in research.pending_proposals(conn, sid) if p["field"] == "sector")
    research.accept_proposal(conn, sector["id"], override_verified=True)
    assert repo.get_startup(conn, sid)["sector"] == "Fintech"


def test_newer_run_supersedes_pending_field_proposals(conn, sid):
    research.start_research(conn, sid, "quick", FakeProvider())
    research.start_research(conn, sid, "deep", FakeProvider())
    pending = [p for p in research.pending_proposals(conn, sid) if p["field"] == "total_raised"]
    assert len(pending) == 1


def test_prompt_reuses_known_information(conn, sid):
    repo.add_source(conn, sid, "https://acme.io/about")
    p = FakeProvider()
    research.start_research(conn, sid, "quick", p)
    assert "sector: Payments (verified by the scout)" in p.prompts[0]
    assert "https://acme.io/about" in p.prompts[0]
    assert "total_raised" in p.prompts[0].split("Unknown fields")[1]


# --- Anthropic provider with a fake client (no live calls) -------------------------

def _resp(content, stop="end_turn"):
    return SimpleNamespace(content=content, stop_reason=stop, model="claude-opus-5-5",
                           usage=SimpleNamespace(input_tokens=100, output_tokens=50,
                                                 server_tool_use=SimpleNamespace(web_search_requests=1)))


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _client(responses):
    msgs = FakeMessages(responses)
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs), messages=msgs), msgs


def test_anthropic_provider_parses_and_collects_urls():
    import json
    search = SimpleNamespace(type="web_search_tool_result", content=[SimpleNamespace(url=SRC)])
    text = SimpleNamespace(type="text", text=json.dumps({"summary": "s", "fields": [], "founders": [], "signals": [],
                                                         "unknowns": [], "open_questions": []}), citations=None)
    client, msgs = _client([_resp([search], "pause_turn"), _resp([text])])
    r = AnthropicProvider(client=client).research("Company: Acme", "quick")
    assert r.retrieved_urls == {SRC} and r.web_searches == 2 and r.input_tokens == 200
    assert len(msgs.calls) == 2  # resumed once after pause_turn
    first = msgs.calls[0]
    assert first["model"] == "claude-opus-5-5"
    assert first["tools"][0]["max_uses"] == providers.MODES["quick"]["max_searches"]
    assert first["output_config"]["format"]["type"] == "json_schema"


def test_anthropic_provider_refusal_and_truncation():
    client, _ = _client([_resp([], "refusal")])
    with pytest.raises(ProviderError, match="declined"):
        AnthropicProvider(client=client).research("x", "quick")
    trunc = SimpleNamespace(type="text", text='{"summary": "cut', citations=None)
    client, _ = _client([_resp([trunc], "max_tokens")])
    with pytest.raises(ProviderError, match="before finishing"):
        AnthropicProvider(client=client).research("x", "deep")


def test_anthropic_provider_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    ok, reason = AnthropicProvider().available()
    assert not ok and "ANTHROPIC_API_KEY" in reason
