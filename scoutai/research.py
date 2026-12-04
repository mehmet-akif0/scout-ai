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
from datetime import datetime, timedelta

from . import market, repo
from .db import now_iso
from .providers import MODES, ProviderError, ProviderResult, RESEARCHABLE_FIELDS, redact

REUSE_DAYS = 14
STALE_RUN_MINUTES = 15
OUTDATED_DAYS = 45

SENSITIVE_FIELDS = {"total_raised", "last_round", "funding_history", "revenue", "customers", "employees",
                    "traction", "founded_year"}
INTERPRETIVE_FIELDS = {"name", "one_liner", "description", "sector", "business_model", "why_now", "target_customers",
                       "geography", "stage"}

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


def latest_success(conn, startup_id: int, mode: str | None = None) -> dict | None:
    sql = "SELECT * FROM research_runs WHERE startup_id=? AND status IN ('succeeded','partial') AND mode NOT IN ('memo', 'market')"
    params: list = [startup_id]
    if mode == "market":
        sql = sql.replace("mode NOT IN ('memo', 'market')", "mode = 'market'")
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


def start_research(conn, startup_id: int, mode: str, provider, force: bool = False) -> int:
    """Run research. Must only be called from an explicit user action. Returns the run id."""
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

    try:
        result = provider.research(build_prompt(conn, startup_id, mode), mode)
    except ProviderError as e:
        _finish(conn, run_id, "failed", error=e.user_message)
        return run_id
    except Exception as e:  # never leak details such as headers or keys
        _finish(conn, run_id, "failed", error=f"Unexpected error ({type(e).__name__}). Nothing was saved.")
        return run_id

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


def validate(data: dict, retrieved_urls: set[str] | None, startup: dict) -> tuple[list[dict], list[str]]:
    """Turn provider output into proposals. Returns (proposals, dropped_reasons)."""
    proposals, dropped = [], []

    def usable_sources(urls):
        urls = [u for u in (urls or []) if isinstance(u, str) and u.startswith("http")]
        if retrieved_urls is not None:
            urls = [u for u in urls if u in retrieved_urls]
        return urls

    for item in data.get("fields") or []:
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

    for f in data.get("founders") or []:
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

    for sig in data.get("signals") or []:
        text = repo.clean(sig.get("text"))
        if not text or sig.get("kind") not in ("positive", "risk"):
            continue
        urls = usable_sources(sig.get("source_urls"))
        claim = sig.get("claim_type") if urls else "ai_interpretation"
        proposals.append({"kind": "signal", "field": sig["kind"], "value": text, "claim_type": claim,
                          "source_urls": urls, "evidence_quote": None, "previous_value": None})

    for c in data.get("competitors") or []:
        name = repo.clean(c.get("name"))
        if not name:
            continue
        urls = usable_sources(c.get("source_urls"))
        payload = {k: repo.clean(c.get(k)) for k in ("name", "website", "description", "difference")}
        if payload["website"] and not payload["website"].lower().startswith(("http://", "https://")):
            payload["website"] = None
        claim = c.get("claim_type") if urls and c.get("claim_type") != "ai_interpretation" else "ai_interpretation"
        if not urls:
            for k in ("description", "difference"):
                if payload[k] and any(ch.isdigit() for ch in payload[k]):
                    dropped.append(f"Competitor {name}: unsourced figures in the {k} – removed")
                    payload[k] = None
        proposals.append({"kind": "competitor", "field": None, "value": name, "payload": payload,
                          "claim_type": claim, "source_urls": urls, "evidence_quote": None, "previous_value": None})

    for m in data.get("market_inputs") or []:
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

    for q in data.get("open_questions") or []:
        if repo.clean(q):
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
            if p["kind"] in ("field", "market_input"):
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
    elif p["kind"] == "competitor":
        payload = json.loads(p["payload"] or "{}")
        market.add_competitor(conn, sid, payload.get("name") or p["value"], payload.get("website"),
                              payload.get("description"), payload.get("difference"), claim_type=p["claim_type"],
                              source_url=urls[0] if urls else None, origin="research")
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
