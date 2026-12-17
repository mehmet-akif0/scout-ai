"""Research runs: execution controls, validation and the review/accept workflow.

Guarantees:
- A paid request only starts from ``start_research`` (called from an explicit
  button click). Rendering never calls it.
- A run row is committed *before* the provider is called, so a rerun, double
  click or second tab sees it and is blocked.
- Recent results are reused: a new run of the same mode within REUSE_DAYS needs
  ``force=True``.
- Nothing the provider returns touches the company record until the user accepts
  a proposal. Verified fields cannot be overwritten without an explicit override.
- Sensitive facts (money, counts, credentials) without a retrieved source are
  dropped and recorded as unknown, never stored as proposals.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta

from . import funding, market, repo, traction
from .db import now_iso
from .providers import MODES, ProviderError, ProviderResult, RESEARCHABLE_FIELDS, redact

REUSE_DAYS = 14
STALE_RUN_MINUTES = 15
OUTDATED_DAYS = 45

SENSITIVE_FIELDS = {"total_raised", "last_round", "funding_history", "revenue", "customers", "employees",
                    "traction", "founded_year"}
INTERPRETIVE_FIELDS = {"name", "one_liner", "description", "sector", "business_model", "why_now", "target_customers",
                       "geography", "stage"}

MONEY_KINDS = {"revenue", "arr", "mrr", "gmv"}
_FIXED_METRIC_NAMES = {"arr": "ARR", "mrr": "MRR", "paying_customers": "Paying customers", "users": "Active users",
                       "employees": "Headcount", "revenue_growth": "Revenue growth (reported)"}
_GRAN_WORD = {"year": "annual", "quarter": "quarterly", "month": "monthly"}


def metric_display_name(kind: str, label: str | None, gran: str) -> str | None:
    """The metric name a finding is stored under. Revenue and GMV carry their period length in the
    name, so an annual figure is never charted next to a monthly one."""
    if kind in _FIXED_METRIC_NAMES:
        return _FIXED_METRIC_NAMES[kind]
    if kind == "revenue":
        return f"Revenue ({_GRAN_WORD[gran]})"
    if kind == "gmv":
        return f"GMV ({_GRAN_WORD[gran]})"
    label = repo.clean(label)
    return label[:60] if label else None


CLAIM_LABELS = {"sourced_fact": "Sourced fact", "company_reported": "Company-reported",
                "ai_interpretation": "AI interpretation", "user_note": "Your note"}


class ResearchBlocked(Exception):
    def __init__(self, kind: str, message: str, run: dict | None = None):
        super().__init__(message)
        self.kind = kind  # 'credentials' | 'in_progress' | 'recent' | 'missing'
        self.message = message
        self.run = run


class VerifiedConflict(Exception):
    pass


def _parse(ts: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(ts) if ts else None
    except ValueError:
        return None


# --- run bookkeeping --------------------------------------------------------------

def mark_stale_runs(conn, now: datetime | None = None) -> int:
    """Runs left 'running' (app closed mid-request) become 'interrupted'."""
    cutoff = ((now or datetime.now()) - timedelta(minutes=STALE_RUN_MINUTES)).isoformat(sep=" ")
    with conn:
        return conn.execute(
            """UPDATE research_runs SET status='interrupted', finished_at=?,
               error='Interrupted: the app stopped before this run finished. Nothing was saved.'
               WHERE status='running' AND started_at < ?""", (now_iso(), cutoff)).rowcount


def runs_for(conn, startup_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM research_runs WHERE startup_id=? ORDER BY id DESC", (startup_id,))]


def research_overview(conn) -> dict[int, dict]:
    """Per company: date of the last finished company research and the number of findings to review.
    One query each, for list pages."""
    out: dict[int, dict] = {}
    for sid, finished in conn.execute(
            "SELECT startup_id, MAX(finished_at) FROM research_runs WHERE status IN ('succeeded','partial') "
            "AND mode NOT IN ('memo', 'ic') GROUP BY startup_id"):
        out.setdefault(sid, {"last": None, "pending": 0})["last"] = finished
    for sid, n in conn.execute("SELECT startup_id, COUNT(*) FROM research_proposals WHERE status='pending' "
                               "GROUP BY startup_id"):
        out.setdefault(sid, {"last": None, "pending": 0})["pending"] = n
    return out


def latest_success(conn, startup_id: int, mode: str | None = None) -> dict | None:
    sql = "SELECT * FROM research_runs WHERE startup_id=? AND status IN ('succeeded','partial') AND mode NOT IN ('memo', 'ic', 'market')"
    params: list = [startup_id]
    if mode == "market":
        sql = sql.replace("mode NOT IN ('memo', 'ic', 'market')", "mode = 'market'")
    elif mode:
        # A deep run also satisfies a quick-scan request.
        sql += " AND mode IN (?, 'deep')" if mode == "quick" else " AND mode = ?"
        params.append(mode)
    row = conn.execute(sql + " ORDER BY id DESC LIMIT 1", params).fetchone()
    return dict(row) if row else None


def freshness(run: dict | None, now: datetime | None = None) -> dict:
    if not run:
        return {"label": "Never researched", "outdated": True, "days": None}
    finished = _parse(run.get("finished_at") or run.get("started_at"))
    days = ((now or datetime.now()) - finished).days if finished else None
    when = "today" if days == 0 else f"{days} day{'s' if days != 1 else ''} ago"
    outdated = days is None or days > OUTDATED_DAYS
    return {"label": f"Researched {when}" + (" – may be outdated" if outdated else ""), "outdated": outdated,
            "days": days}


def check_can_start(conn, startup_id: int, mode: str, provider, force: bool = False,
                    now: datetime | None = None) -> None:
    if mode not in MODES:
        raise ValueError(mode)
    if repo.get_startup(conn, startup_id) is None:
        raise ResearchBlocked("missing", "This company no longer exists.")
    ok, reason = provider.available()
    if not ok:
        raise ResearchBlocked("credentials", reason)
    now = now or datetime.now()
    running = conn.execute(
        "SELECT * FROM research_runs WHERE startup_id=? AND status='running' ORDER BY id DESC LIMIT 1",
        (startup_id,)).fetchone()
    if running:
        started = _parse(running["started_at"])
        if started and now - started < timedelta(minutes=STALE_RUN_MINUTES):
            raise ResearchBlocked("in_progress", "Research for this company is already running.", dict(running))
    if not force:
        recent = latest_success(conn, startup_id, mode)
        finished = _parse(recent["finished_at"]) if recent else None
        if finished and now - finished < timedelta(days=REUSE_DAYS):
            raise ResearchBlocked(
                "recent",
                f"{MODES[recent['mode']]['label']} already ran {freshness(recent, now)['label'].lower()[11:]}. "
                "Its findings are in the review list and history on this tab; run again only if you need "
                "fresher information.", recent)


def build_prompt(conn, startup_id: int, mode: str) -> str:
    s = repo.get_startup(conn, startup_id)
    meta = repo.field_meta(conn, startup_id)
    founders = repo.list_founders(conn, startup_id)
    sources = repo.list_sources(conn, startup_id)
    known, unknown = [], []
    for f in RESEARCHABLE_FIELDS:
        v = repo.clean(s.get(f))
        if v:
            flag = " (verified by the scout)" if meta.get(f, {}).get("verified") else ""
            known.append(f"- {f}: {v}{flag}")
        else:
            unknown.append(f)
    lines = [f"Company: {s['name']}"]
    if s.get("website"):
        lines.append(f"Website: {s['website']}")
    lines.append(f"Research depth: {MODES[mode]['label']}")
    if mode == "market":
        comps = market.list_competitors(conn, startup_id)
        inputs = market.get_inputs(conn, startup_id)
        for f in ("one_liner", "product", "target_customers", "sector", "geography", "business_model"):
            if repo.clean(s.get(f)):
                lines.append(f"{repo.FIELD_LABELS[f]}: {s[f]}")
        lines.append("Competitors the scout already has (don't repeat them): "
                     + (", ".join(c["name"] for c in comps) or "none"))
        if inputs:
            lines.append("Market inputs already set: " + "; ".join(
                f"{market.INPUT_LABELS[k]} = {v['value']}" for k, v in inputs.items()))
        return "\n".join(lines)
    if mode == "link":
        lines.append("Start by reading the website above with web_fetch. The company name and one-liner were "
                     "auto-filled from the page title and may be wrong: propose the real company name as 'name'.")
    lines.append("\nAlready known:\n" + ("\n".join(known) if known else "- nothing yet"))
    if founders:
        lines.append("Known founders: " + "; ".join(f"{f['name']} ({f['role'] or 'role unknown'})" for f in founders))
    lines.append("\nUnknown fields to look for: " + ", ".join(unknown or ["none – look for updates and risks"]))
    if sources:
        lines.append("Sources the scout already has (reuse before searching again):\n" +
                     "\n".join(f"- {x['url']}" for x in sources[:15]))
    return "\n".join(lines)


def start_research(conn, startup_id: int, mode: str, provider, force: bool = False, progress=None) -> int:
    """Run research. Must only be called from an explicit user action. Returns the run id.

    `progress` (optional callable(str)) receives the real stages as they happen; no percentages.
    If showing a stage raises a control-flow exception (for example the UI asking to rerun because the
    user clicked something), the run still finishes and saves first; the exception is re-raised after,
    so a paid result is never lost to a page interaction."""
    deferred: list[BaseException] = []

    def say(text):
        if not progress:
            return
        try:
            progress(text)
        except Exception:  # a display problem must never break the run
            pass
        except BaseException as e:  # noqa: B036 - re-raised once the run is saved
            if not deferred:
                deferred.append(e)

    run_id = _start_research(conn, startup_id, mode, provider, force, say)
    if deferred:
        raise deferred[0]
    return run_id


def _start_research(conn, startup_id: int, mode: str, provider, force: bool, say) -> int:

    # BEGIN IMMEDIATE makes check-then-insert atomic across tabs/processes.
    conn.execute("BEGIN IMMEDIATE")
    try:
        check_can_start(conn, startup_id, mode, provider, force)
        run_id = conn.execute(
            "INSERT INTO research_runs (startup_id, mode, provider, model, status, started_at) VALUES (?,?,?,?,?,?)",
            (startup_id, mode, provider.name, getattr(provider, "model", None), "running", now_iso())).lastrowid
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise

    say("Run recorded: a second click or tab can't start it again")
    cfg = MODES[mode]
    say(f"Searching the web and reading sources with {getattr(provider, 'model', provider.name)} "
        f"(up to {cfg['max_searches']} searches" + (f" and {cfg['max_fetches']} page reads)" if cfg["max_fetches"] else ")"))
    reporter = hasattr(provider, "progress")
    if reporter:
        provider.progress = say
    try:
        result = provider.research(build_prompt(conn, startup_id, mode), mode)
    except ProviderError as e:
        _finish(conn, run_id, "failed", error=e.user_message)
        return run_id
    except Exception as e:  # never leak details such as headers or keys
        _finish(conn, run_id, "failed", error=f"Unexpected error ({type(e).__name__}). Nothing was saved.")
        return run_id
    finally:
        if reporter:
            provider.progress = None

    n_pages = len(result.retrieved_urls) if result.retrieved_urls is not None else None
    say("Checking every finding against " + (f"the {n_pages} pages actually retrieved" if n_pages is not None
                                             else "its cited sources"))
    try:
        stored, dropped = save_proposals(conn, run_id, startup_id, result)
    except Exception as e:
        _finish(conn, run_id, "failed", error=f"Could not process the result ({type(e).__name__}). Nothing was saved.")
        return run_id
    notes = {"dropped": dropped, "unknowns": result.data.get("unknowns") or [],
             "retrieved_urls": sorted(result.retrieved_urls or [])}
    status = "partial" if result.partial else "succeeded"
    _finish(conn, run_id, status, summary=redact(result.data.get("summary")), notes=json.dumps(notes),
            error=result.partial_reason, usage=result, raw=json.dumps(result.data)[:200_000])
    say(f"Saved {stored} finding{'s' if stored != 1 else ''} for your review"
        + (f"; {len(dropped)} removed for lack of evidence" if dropped else ""))
    return run_id


def _finish(conn, run_id, status, error=None, summary=None, notes=None, usage: ProviderResult | None = None,
            raw=None):
    with conn:
        conn.execute(
            """UPDATE research_runs SET status=?, finished_at=?, error=?, summary=?, notes=?, input_tokens=?,
               output_tokens=?, web_searches=?, raw_json=?, model=COALESCE(?, model) WHERE id=?""",
            (status, now_iso(), redact(error) if error else None, summary, notes,
             usage.input_tokens if usage else None, usage.output_tokens if usage else None,
             usage.web_searches if usage else None, raw, usage.model if usage else None, run_id))


# --- validation ---------------------------------------------------------------------

def _norm(v) -> str:
    return " ".join(str(v or "").lower().split())


def _items(data: dict, key: str) -> list[dict]:
    """A list of objects from provider output; anything malformed is skipped, never raised on."""
    value = data.get(key) if isinstance(data, dict) else None
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def validate(data: dict, retrieved_urls: set[str] | None, startup: dict) -> tuple[list[dict], list[str]]:
    """Turn provider output into proposals. Returns (proposals, dropped_reasons)."""
    proposals, dropped = [], []
    if not isinstance(data, dict):
        return [], ["The result had an unexpected shape – nothing could be used"]

    def usable_sources(urls):
        urls = [u for u in (urls or []) if isinstance(u, str) and u.startswith("http")]
        if retrieved_urls is not None:
            urls = [u for u in urls if u in retrieved_urls]
        return urls

    for item in _items(data, "fields"):
        field, value = item.get("field"), repo.clean(item.get("value"))
        claim = item.get("claim_type")
        if field not in RESEARCHABLE_FIELDS or not value or value.lower() in {"unknown", "n/a", "none", "not found"}:
            continue
        urls = usable_sources(item.get("source_urls"))
        label = repo.FIELD_LABELS.get(field, field)
        if claim == "ai_interpretation":
            if field in SENSITIVE_FIELDS:
                dropped.append(f"{label}: AI estimate rejected – needs a source")
                continue
        elif not urls:
            if field in SENSITIVE_FIELDS:
                dropped.append(f"{label}: no verifiable source – kept as unknown")
                continue
            claim = "ai_interpretation" if field in INTERPRETIVE_FIELDS else None
            if claim is None:
                dropped.append(f"{label}: no verifiable source – kept as unknown")
                continue
        if _norm(value) == _norm(startup.get(field)):
            continue  # nothing new
        proposals.append({"kind": "field", "field": field, "value": value, "claim_type": claim,
                          "source_urls": urls, "evidence_quote": repo.clean(item.get("evidence_quote")),
                          "previous_value": repo.clean(startup.get(field))})

    for f in _items(data, "founders"):
        name = repo.clean(f.get("name"))
        if not name:
            continue
        urls = usable_sources(f.get("source_urls"))
        payload = {k: repo.clean(f.get(k)) for k in ("name", "role", "education", "experience", "profile_url")}
        if not urls:
            # Without a source we keep only the name; credentials are never taken on trust.
            if payload["education"] or payload["experience"]:
                dropped.append(f"Founder {name}: background had no verifiable source – removed")
            payload["education"] = payload["experience"] = None
            claim = "ai_interpretation"
        else:
            claim = f.get("claim_type") if f.get("claim_type") != "ai_interpretation" else "company_reported"
        proposals.append({"kind": "founder", "field": None, "value": name, "payload": payload,
                          "claim_type": claim, "source_urls": urls, "evidence_quote": None, "previous_value": None})

    for sig in _items(data, "signals"):
        text = repo.clean(sig.get("text"))
        if not text or sig.get("kind") not in ("positive", "risk"):
            continue
        urls = usable_sources(sig.get("source_urls"))
        claim = sig.get("claim_type") if urls else "ai_interpretation"
        proposals.append({"kind": "signal", "field": sig["kind"], "value": text, "claim_type": claim,
                          "source_urls": urls, "evidence_quote": None, "previous_value": None})

    for c in _items(data, "competitors"):
        name = repo.clean(c.get("name"))
        if not name:
            continue
        urls = usable_sources(c.get("source_urls"))
        payload = {k: repo.clean(c.get(k)) for k in ("name", "website", "description", "difference",
                                                    "target_customers", "business_model", "pricing")}
        if payload["website"] and not payload["website"].lower().startswith(("http://", "https://")):
            payload["website"] = None
        claim = c.get("claim_type") if urls and c.get("claim_type") != "ai_interpretation" else "ai_interpretation"
        if payload["pricing"] and claim == "ai_interpretation":
            dropped.append(f"Competitor {name}: price without a source – removed")
            payload["pricing"] = None
        if not urls:
            for k in ("description", "difference"):
                if payload[k] and any(ch.isdigit() for ch in payload[k]):
                    dropped.append(f"Competitor {name}: unsourced figures in the {k} – removed")
                    payload[k] = None
        proposals.append({"kind": "competitor", "field": None, "value": name, "payload": payload,
                          "claim_type": claim, "source_urls": urls, "evidence_quote": None, "previous_value": None})

    for m in _items(data, "market_inputs"):
        key = m.get("input")
        if key not in ("customers", "price"):
            continue
        label = market.INPUT_LABELS[key]
        value = m.get("value")
        urls = usable_sources(m.get("source_urls"))
        if not isinstance(value, (int, float)) or value <= 0:
            continue
        if m.get("claim_type") == "ai_interpretation" or not urls:
            dropped.append(f"{label}: no verifiable source – kept as unknown")
            continue
        payload = {"description": repo.clean(m.get("description")),
                   "currency": (repo.clean(m.get("currency")) or "").upper()[:3] or None}
        proposals.append({"kind": "market_input", "field": key, "value": f"{value:g}", "payload": payload,
                          "claim_type": m.get("claim_type"), "source_urls": urls,
                          "evidence_quote": repo.clean(m.get("evidence_quote")), "previous_value": None})

    for m in _items(data, "metrics"):
        kind = m.get("metric")
        value = m.get("value")
        if kind not in ("revenue", "arr", "mrr", "gmv", "paying_customers", "users", "employees", "revenue_growth",
                        "other"):
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            continue
        what = repo.clean(m.get("label")) or kind.replace("_", " ")
        try:
            period, gran = traction.normalize_any_period(m.get("period"))
        except ValueError:
            dropped.append(f"{what.capitalize()}: no clear period – not charted")
            continue
        urls = usable_sources(m.get("source_urls"))
        if m.get("claim_type") == "ai_interpretation" or not urls:
            dropped.append(f"{what.capitalize()} ({period}): no verifiable source – kept as unknown")
            continue
        unit = (repo.clean(m.get("unit")) or "").strip()
        if kind in MONEY_KINDS:
            unit = unit.upper()
            if not re.fullmatch(r"[A-Z]{3}", unit):
                dropped.append(f"{what.capitalize()} ({period}): currency unclear – not stored")
                continue
        if kind == "revenue_growth":
            unit = "%"
        if value < 0 and unit != "%":
            continue
        name = metric_display_name(kind, m.get("label"), gran)
        if not name:
            continue
        proposals.append({"kind": "metric", "field": f"{name}|{period}", "value": f"{value:g}",
                          "payload": {"metric": name, "period": period, "unit": unit or None},
                          "claim_type": m.get("claim_type"), "source_urls": urls,
                          "evidence_quote": repo.clean(m.get("evidence_quote")), "previous_value": None})

    for r in _items(data, "funding_rounds"):
        name = repo.clean(r.get("round"))
        if not name:
            continue
        urls = usable_sources(r.get("source_urls"))
        if r.get("claim_type") == "ai_interpretation" or not urls:
            dropped.append(f"Funding round {name}: no verifiable source – kept as unknown")
            continue
        date = funding.normalize_date(r.get("date"))
        amount = r.get("amount")
        currency = (repo.clean(r.get("currency")) or "").upper()
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount <= 0:
            amount = None
        elif not re.fullmatch(r"[A-Z]{3}", currency):
            dropped.append(f"Funding round {name}: amount without a clear currency – shown as undisclosed")
            amount = None
        investors = [i for i in (repo.clean(x) for x in (r.get("investors") or []) if isinstance(x, str)) if i]
        payload = {"round": name, "date": date, "amount": amount, "currency": currency if amount else None,
                   "investors": investors}
        proposals.append({"kind": "funding_round", "field": f"{name.lower()}|{date or ''}",
                          "value": name, "payload": payload, "claim_type": r.get("claim_type"),
                          "source_urls": urls, "evidence_quote": repo.clean(r.get("evidence_quote")),
                          "previous_value": None})

    for e in _items(data, "events"):
        title = repo.clean(e.get("title"))
        date = funding.normalize_date(e.get("date"))
        if not title:
            continue
        urls = usable_sources(e.get("source_urls"))
        if not date:
            dropped.append(f"Event “{title}”: no clear date – not on the timeline")
            continue
        if e.get("claim_type") == "ai_interpretation" or not urls:
            dropped.append(f"Event “{title}”: no verifiable source – left out")
            continue
        proposals.append({"kind": "event", "field": e.get("kind") if e.get("kind") in funding.EVENT_KINDS else "other",
                          "value": title, "payload": {"date": date}, "claim_type": e.get("claim_type"),
                          "source_urls": urls, "evidence_quote": None, "previous_value": None})

    for r in _items(data, "risks"):
        text = repo.clean(r.get("risk"))
        if not text:
            continue
        urls = usable_sources(r.get("source_urls"))
        claim = r.get("claim_type") if urls and r.get("claim_type") != "ai_interpretation" else "ai_interpretation"
        basis = repo.clean(r.get("basis"))
        if basis and not urls and any(ch.isdigit() for ch in basis):
            dropped.append(f"Risk “{text[:40]}”: unsourced figures in its basis – basis removed")
            basis = None
        proposals.append({"kind": "risk", "field": "risk", "value": text,
                          "payload": {"basis": basis, "question": repo.clean(r.get("question"))},
                          "claim_type": claim, "source_urls": urls, "evidence_quote": None, "previous_value": None})

    for q in (data.get("open_questions") if isinstance(data.get("open_questions"), list) else []):
        if isinstance(q, str) and repo.clean(q):
            proposals.append({"kind": "question", "field": "question", "value": repo.clean(q),
                              "claim_type": "ai_interpretation", "source_urls": [], "evidence_quote": None,
                              "previous_value": None})
    return proposals, dropped


def save_proposals(conn, run_id: int, startup_id: int, result: ProviderResult) -> tuple[int, list[str]]:
    startup = repo.get_startup(conn, startup_id)
    proposals, dropped = validate(result.data, result.retrieved_urls, startup)
    with conn:
        # A newer run supersedes older pending proposals for the same field.
        for p in proposals:
            if p["kind"] in ("field", "market_input", "metric", "funding_round"):
                conn.execute("""UPDATE research_proposals SET status='superseded', decided_at=?
                                WHERE startup_id=? AND kind=? AND field=? AND status='pending'""",
                             (now_iso(), startup_id, p["kind"], p["field"]))
        for p in proposals:
            conn.execute(
                """INSERT INTO research_proposals (run_id, startup_id, kind, field, value, payload, claim_type,
                   source_urls, evidence_quote, previous_value) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (run_id, startup_id, p["kind"], p["field"], p["value"], json.dumps(p.get("payload")) if p.get("payload") else None,
                 p["claim_type"], json.dumps(p["source_urls"]), p["evidence_quote"], p["previous_value"]))
    return len(proposals), dropped


# --- review ---------------------------------------------------------------------------

def pending_proposals(conn, startup_id: int | None = None) -> list[dict]:
    sql = "SELECT p.*, s.name AS startup_name FROM research_proposals p JOIN startups s ON s.id=p.startup_id WHERE p.status='pending'"
    params = []
    if startup_id:
        sql += " AND p.startup_id=?"
        params.append(startup_id)
    rows = [dict(r) for r in conn.execute(sql + " ORDER BY p.id", params)]
    for r in rows:
        r["source_urls"] = json.loads(r["source_urls"] or "[]")
        r["payload"] = json.loads(r["payload"]) if r["payload"] else None
    return rows


def conflict_for(conn, proposal: dict) -> str | None:
    """'verified' if accepting would replace a value the user verified, 'replace' if it
    would replace any existing value, else None."""
    if proposal["kind"] == "market_input":
        current = market.get_inputs(conn, proposal["startup_id"]).get(proposal["field"])
        if not current or market.parse_number(current["value"]) == market.parse_number(proposal["value"]):
            return None
        return "verified" if current.get("origin") == "manual" else "replace"
    if proposal["kind"] == "metric":
        payload = _payload(proposal)
        current = traction.get_metric(conn, proposal["startup_id"], payload.get("metric"), payload.get("period"))
        if not current or abs(current["value"] - float(proposal["value"])) < 1e-9:
            return None
        return "verified" if (current.get("origin") or "manual") == "manual" else "replace"
    if proposal["kind"] == "funding_round":
        payload = _payload(proposal)
        match = _matching_round(conn, proposal["startup_id"], payload)
        if not match or match.get("amount") is None or payload.get("amount") is None:
            return None
        if abs(match["amount"] - payload["amount"]) < 1e-9 and (match.get("currency") or "") == (payload.get("currency") or ""):
            return None
        return "verified" if (match.get("origin") or "manual") == "manual" else "replace"
    if proposal["kind"] != "field":
        return None
    s = repo.get_startup(conn, proposal["startup_id"])
    current = repo.clean(s.get(proposal["field"])) if s else None
    if not current or _norm(current) == _norm(proposal["value"]):
        return None
    meta = repo.field_meta(conn, proposal["startup_id"]).get(proposal["field"], {})
    if meta.get("origin") in ("placeholder", "link") and not meta.get("verified"):
        return None  # auto-filled from a pasted link; research may refine it
    return "verified" if meta.get("verified") else "replace"


def _payload(p: dict) -> dict:
    payload = p.get("payload")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            payload = None
    return payload if isinstance(payload, dict) else {}


def _matching_round(conn, startup_id: int, payload: dict) -> dict | None:
    name = (payload.get("round") or "").strip().lower()
    return next((r for r in funding.list_rounds(conn, startup_id)
                 if r["round"].strip().lower() == name and (r.get("announced") or None) == payload.get("date")), None)


def accept_proposal(conn, proposal_id: int, override_verified: bool = False) -> None:
    row = conn.execute("SELECT * FROM research_proposals WHERE id=?", (proposal_id,)).fetchone()
    if row is None:
        raise KeyError(proposal_id)
    p = dict(row)
    if p["status"] != "pending":
        raise ValueError("This proposal was already handled.")
    urls = json.loads(p["source_urls"] or "[]")
    sid = p["startup_id"]
    if p["kind"] == "field":
        if conflict_for(conn, p) == "verified" and not override_verified:
            raise VerifiedConflict(f"{repo.FIELD_LABELS.get(p['field'], p['field'])} was verified by you. "
                                   "Confirm the override to replace it.")
        repo.update_startup(conn, sid, {p["field"]: p["value"]}, origin="research", claim_type=p["claim_type"],
                            source_url=urls[0] if urls else None, verified=False)
    elif p["kind"] == "founder":
        payload = json.loads(p["payload"] or "{}")
        existing = {repo.normalize_name(f["name"]): f for f in repo.list_founders(conn, sid)}
        match = existing.get(repo.normalize_name(payload.get("name")))
        if match:
            fill = {k: v for k, v in payload.items() if v and not match.get(k)}
            if fill:
                with conn:
                    conn.execute(f"UPDATE founders SET {', '.join(f'{k}=?' for k in fill)} WHERE id=?",
                                 [*fill.values(), match["id"]])
        else:
            repo.add_founder(conn, sid, payload.get("name"), payload.get("role"), payload.get("education"),
                             payload.get("experience"), payload.get("profile_url"), claim_type=p["claim_type"],
                             source_url=urls[0] if urls else None)
    elif p["kind"] == "signal":
        repo.add_evidence(conn, sid, p["field"], p["value"], p["claim_type"], urls[0] if urls else None)
    elif p["kind"] == "question":
        repo.add_evidence(conn, sid, "question", p["value"], "ai_interpretation")
    elif p["kind"] == "risk":
        payload = _payload(p)
        repo.add_evidence(conn, sid, "risk", p["value"], p["claim_type"], urls[0] if urls else None,
                          basis=payload.get("basis"), follow_up=payload.get("question"))
    elif p["kind"] == "metric":
        payload = _payload(p)
        if conflict_for(conn, p) == "verified" and not override_verified:
            raise VerifiedConflict(f"You entered {payload.get('metric')} for {payload.get('period')} yourself. "
                                   "Confirm the override to replace it.")
        traction.add_metric(conn, sid, payload.get("metric"), payload.get("period"), float(p["value"]),
                            payload.get("unit"), p["claim_type"], urls[0] if urls else None,
                            evidence_quote=p.get("evidence_quote"), origin="research")
    elif p["kind"] == "funding_round":
        payload = _payload(p)
        conflict = conflict_for(conn, p)
        if conflict == "verified" and not override_verified:
            raise VerifiedConflict(f"You entered the {payload.get('round')} round yourself. "
                                   "Confirm the override to replace its amount.")
        match = _matching_round(conn, sid, payload)
        if match and conflict:
            with conn:
                conn.execute("""UPDATE funding_rounds SET amount=?, currency=?, claim_type=?, source_url=?,
                                evidence_quote=?, origin='research' WHERE id=?""",
                             (payload.get("amount"), payload.get("currency"), p["claim_type"],
                              urls[0] if urls else None, p.get("evidence_quote"), match["id"]))
        else:
            funding.add_round(conn, sid, payload.get("round") or p["value"], payload.get("date"),
                              payload.get("amount"), payload.get("currency"), payload.get("investors"),
                              claim_type=p["claim_type"], source_url=urls[0] if urls else None,
                              evidence_quote=p.get("evidence_quote"), origin="research")
    elif p["kind"] == "event":
        payload = _payload(p)
        funding.add_event(conn, sid, payload.get("date"), p["value"], p["field"] or "other",
                          claim_type=p["claim_type"], source_url=urls[0] if urls else None, origin="research")
    elif p["kind"] == "competitor":
        payload = json.loads(p["payload"] or "{}")
        market.add_competitor(conn, sid, payload.get("name") or p["value"], payload.get("website"),
                              payload.get("description"), payload.get("difference"), claim_type=p["claim_type"],
                              source_url=urls[0] if urls else None, origin="research",
                              target_customers=payload.get("target_customers"),
                              business_model=payload.get("business_model"), pricing=payload.get("pricing"))
    elif p["kind"] == "market_input":
        if conflict_for(conn, p) == "verified" and not override_verified:
            raise VerifiedConflict(f"You entered {market.INPUT_LABELS[p['field']].lower()} yourself. "
                                   "Confirm the override to replace it.")
        payload = json.loads(p["payload"] or "{}")
        market.set_input(conn, sid, p["field"], p["value"], claim_type=p["claim_type"],
                         source_url=urls[0] if urls else None, origin="research")
        inputs = market.get_inputs(conn, sid)
        if p["field"] == "customers" and payload.get("description") and "customer_label" not in inputs:
            market.set_input(conn, sid, "customer_label", payload["description"], claim_type=p["claim_type"],
                             source_url=urls[0] if urls else None, origin="research")
        if p["field"] == "price" and payload.get("currency") and "currency" not in inputs:
            market.set_input(conn, sid, "currency", payload["currency"], origin="research")
    for u in urls:
        repo.add_source(conn, sid, u, note="Added from research")
    with conn:
        conn.execute("UPDATE research_proposals SET status='accepted', decided_at=? WHERE id=?", (now_iso(), proposal_id))


def reject_proposal(conn, proposal_id: int) -> None:
    with conn:
        conn.execute("UPDATE research_proposals SET status='rejected', decided_at=? WHERE id=? AND status='pending'",
                     (now_iso(), proposal_id))


def accept_all_safe(conn, startup_id: int) -> tuple[int, int]:
    """Accept every pending proposal that does not replace an existing value.
    Returns (accepted, skipped_for_review)."""
    accepted = skipped = 0
    for p in pending_proposals(conn, startup_id):
        if conflict_for(conn, p):
            skipped += 1
            continue
        accept_proposal(conn, p["id"])
        accepted += 1
    return accepted, skipped
