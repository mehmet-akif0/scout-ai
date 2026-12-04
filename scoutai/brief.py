"""Investment briefs and side-by-side comparison, built only from the stored record.

No AI call: the brief restates what the record contains, with footnoted
sources, and says plainly where evidence is insufficient.
"""
from __future__ import annotations

from datetime import date

from . import checks, market, repo, research, thesis, traction
from .db import now_iso

INSUFFICIENT = "_Insufficient evidence in the record._"


class _Refs:
    def __init__(self):
        self.urls: list[str] = []

    def cite(self, url: str | None) -> str:
        if not url:
            return ""
        if url not in self.urls:
            self.urls.append(url)
        return f" [{self.urls.index(url) + 1}]"


def _tag(claim_type: str | None) -> str:
    return {"company_reported": " _(company-reported)_", "ai_interpretation": " _(AI interpretation – verify)_"}.get(
        claim_type or "", "")


def generate_brief(conn, startup_id: int) -> str:
    s = repo.get_startup(conn, startup_id)
    meta = repo.field_meta(conn, startup_id)
    founders = repo.list_founders(conn, startup_id)
    positives = repo.list_evidence(conn, startup_id, "positive")
    risks = repo.list_evidence(conn, startup_id, "risk")
    questions = repo.list_evidence(conn, startup_id, "question")
    fit = thesis.evaluate_fit(s, thesis.active_profile(conn))
    refs = _Refs()

    def val(field):
        v = repo.clean(s.get(field))
        if not v:
            return None
        m = meta.get(field, {})
        return f"{v}{_tag(m.get('claim_type'))}{refs.cite(m.get('source_url'))}"

    facts = " · ".join(x for x in [s.get("sector"), s.get("geography"), s.get("stage"), s.get("business_model")] if x)
    out = [f"# {s['name']} — Investment brief", f"_{facts or 'Sector, geography and stage unknown'}_  ",
           f"_Prepared {date.today().isoformat()} · Status: {s.get('status') or 'Discovered'}"
           + (f" · Last verified {s['last_verified_at']}" if s.get("last_verified_at") else " · Not yet verified")
           + "_", ""]

    out.append("## What does the company do?")
    parts = [p for p in [val("one_liner"), val("product")] if p]
    if val("target_customers"):
        parts.append(f"Customers: {val('target_customers')}")
    out.append(" ".join(parts) if parts else INSUFFICIENT)

    out.append("\n## Why now?")
    out.append(val("why_now") or INSUFFICIENT)

    out.append("\n## Market")
    inputs = market.get_inputs(conn, startup_id)
    size = market.compute(inputs)
    if size["tam"] is not None:
        cur = size["currency"]
        seg = size["customer_label"] or "potential customers"
        line = (f"Bottom-up estimate: {market.fmt_number(market.parse_number(inputs['customers']['value']))} {seg}"
                f"{_tag(inputs['customers'].get('claim_type'))}{refs.cite(inputs['customers'].get('source_url'))} × "
                f"{market.fmt_money(market.parse_number(inputs['price']['value']), cur)} a year"
                f"{_tag(inputs['price'].get('claim_type'))}{refs.cite(inputs['price'].get('source_url'))} "
                f"= **TAM {market.fmt_money(size['tam'], cur)}**.")
        if size["sam"] is not None:
            line += (f" Serviceable share {inputs['serviceable_pct']['value']}% → **SAM "
                     f"{market.fmt_money(size['sam'], cur)}**.")
        if size["som"] is not None:
            line += (f" Obtainable share {inputs['obtainable_pct']['value']}% → **SOM "
                     f"{market.fmt_money(size['som'], cur)}**.")
        out.append(line + " _Shares are the scout's assumptions._")
    else:
        out.append(INSUFFICIENT + " Add potential customers and annual price on the Market & rivals tab.")

    out.append("\n## Competition")
    comps = market.list_competitors(conn, startup_id)
    if comps:
        for c in comps:
            bits = " ".join(x for x in [c.get("description"), c.get("difference") and f"Difference: {c['difference']}"]
                            if x)
            out.append(f"- **{c['name']}**" + (f" — {bits}" if bits else "") + _tag(c.get("claim_type"))
                       + refs.cite(c.get("source_url")))
    else:
        out.append(INSUFFICIENT + " No competitors recorded.")

    out.append("\n## Traction")
    sums = traction.summaries(conn, startup_id)
    if sums:
        for name, sm in sums.items():
            last = sm["latest"]
            growth = []
            if sm["mom"] is not None:
                growth.append(f"{traction.fmt_pct(sm['mom'])} MoM")
            if sm["cmgr"] is not None and sm["months"] >= 2:
                growth.append(f"{traction.fmt_pct(sm['cmgr'])} CMGR over {sm['months']} months")
            if sm["yoy"] is not None:
                growth.append(f"{traction.fmt_pct(sm['yoy'])} YoY")
            unit = f" {last['unit']}" if last.get("unit") else ""
            out.append(f"- {name}: {market.fmt_number(last['value'])}{unit} in {last['period']}"
                       + (f" ({', '.join(growth)})" if growth else "") + _tag(last.get("claim_type"))
                       + refs.cite(last.get("source_url")))
    else:
        out.append(val("traction") or INSUFFICIENT)

    out.append("\n## Why this team?")
    if founders:
        for f in founders:
            bits = ", ".join(x for x in [f.get("role"), f.get("experience"), f.get("education")] if x)
            out.append(f"- **{f['name']}**" + (f" — {bits}" if bits else " — background unknown")
                       + _tag(f.get("claim_type")) + refs.cite(f.get("source_url") or f.get("profile_url")))
    else:
        out.append(INSUFFICIENT + " No founders recorded.")

    out.append("\n## Evidence for the opportunity")
    ev = []
    for field in ("traction", "customers", "revenue", "funding_history", "total_raised", "last_round"):
        v = val(field)
        if v:
            ev.append(f"- {repo.FIELD_LABELS[field]}: {v}")
    ev += [f"- {e['text']}{_tag(e['claim_type'])}{refs.cite(e['source_url'])}" for e in positives]
    if fit["checks"]:
        ev.append(f"- Thesis fit: {fit['summary']}")
    out += ev or [INSUFFICIENT]

    out.append("\n## Key risks and open questions")
    rq = [f"- Risk: {e['text']}{_tag(e['claim_type'])}{refs.cite(e['source_url'])}" for e in risks]
    rq = [f"- **Conflict:** {f['text']}" for f in checks.run_checks(conn, startup_id) if f["level"] == "conflict"] + rq
    rq += [f"- Question: {e['text']}" for e in questions]
    missing = repo.missing_fields(s, founders)
    if missing:
        rq.append("- Unknown: " + ", ".join(repo.FIELD_LABELS.get(m, m.title()).lower() for m in missing))
    out += rq or ["_No risks recorded yet – this is a gap, not a strength._"]

    out.append("\n## Recommended next step")
    if s.get("next_action"):
        out.append(s["next_action"] + (f" (due {s['next_action_due']})" if s.get("next_action_due") else ""))
    elif len(missing) >= 4:
        out.append("Complete basic research before discussing: " + ", ".join(missing[:4]) + ".")
    else:
        out.append("_Not decided. Add a next action on the profile._")

    if len(missing) >= 5 or not founders:
        out.insert(4, "> **Evidence is thin.** Several key facts are unknown; treat this brief as a research "
                      "checklist rather than a recommendation.\n")

    if refs.urls:
        out.append("\n## Sources")
        out += [f"{i}. {u}" for i, u in enumerate(refs.urls, 1)]
    return "\n".join(out) + "\n"


def get_brief(conn, startup_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM briefs WHERE startup_id=?", (startup_id,)).fetchone()
    return dict(r) if r else None


def save_brief(conn, startup_id: int, content: str, generated: bool = False) -> None:
    ts = now_iso()
    with conn:
        conn.execute(
            """INSERT INTO briefs (startup_id, content, generated_at, edited_at) VALUES (?,?,?,?)
               ON CONFLICT(startup_id) DO UPDATE SET content=excluded.content,
               generated_at=COALESCE(excluded.generated_at, briefs.generated_at), edited_at=excluded.edited_at""",
            (startup_id, content, ts if generated else None, None if generated else ts))


# --- comparison ------------------------------------------------------------------------

COMPARE_ROWS = ["One-liner", "Founding team", "Problem & product", "Stage", "Geography", "Business model",
                "Traction", "Growth", "Market size", "Competitors", "Consistency checks", "Funding", "Thesis fit", "Positive signals", "Main risks", "Missing information",
                "Research", "Status / next action"]

UNKNOWN = "Unknown"


def compare(conn, startup_ids: list[int]) -> dict[str, dict[str, str]]:
    """Returns {company_name: {row_label: text}} – a consistent table, no scores."""
    profile = thesis.active_profile(conn)
    table = {}
    for sid in startup_ids:
        s = repo.get_startup(conn, sid)
        if not s:
            continue
        founders = repo.list_founders(conn, sid)
        pos = repo.list_evidence(conn, sid, "positive")
        risks = repo.list_evidence(conn, sid, "risk")
        fit = thesis.evaluate_fit(s, profile)
        run = research.latest_success(conn, sid)
        missing = repo.missing_fields(s, founders)

        def v(f):
            return repo.clean(s.get(f)) or UNKNOWN

        team = "; ".join(f"{f['name']} ({f['role'] or 'role ?'})" + (f" – {f['experience']}" if f.get("experience") else "")
                         for f in founders) or UNKNOWN
        product = " ".join(x for x in [repo.clean(s.get("product")), repo.clean(s.get("target_customers")) and
                                       f"For: {s['target_customers']}"] if x) or UNKNOWN
        funding = " · ".join(x for x in [repo.clean(s.get("total_raised")) and f"Raised {s['total_raised']}",
                                         repo.clean(s.get("last_round"))] if x) or v("funding_history")
        traction_text = " · ".join(x for x in [repo.clean(s.get("traction")), repo.clean(s.get("customers")) and
                                          f"Customers: {s['customers']}", repo.clean(s.get("revenue")) and
                                          f"Revenue: {s['revenue']}"] if x) or UNKNOWN
        size = market.compute(market.get_inputs(conn, sid))
        sums = traction.summaries(conn, sid)
        growth = "; ".join(
            f"{name}: {market.fmt_number(sm['latest']['value'])} ({sm['latest']['period']})"
            + (f", {traction.fmt_pct(sm['cmgr'])}/month" if sm["cmgr"] is not None else "")
            for name, sm in sums.items()) or UNKNOWN
        msize = UNKNOWN
        if size["tam"] is not None:
            msize = "TAM " + market.fmt_money(size["tam"], size["currency"]) + "".join(
                f" · {k.upper()} {market.fmt_money(size[k], size['currency'])}" for k in ("sam", "som")
                if size[k] is not None) + " (estimate)"
        comps = ", ".join(c["name"] for c in market.list_competitors(conn, sid)) or "None recorded"
        found = checks.run_checks(conn, sid)
        n_conf = sum(f["level"] == "conflict" for f in found)
        n_unv = sum(f["level"] == "unverified" for f in found)
        consistency = (f"{n_conf} conflict{'s' if n_conf != 1 else ''}, {n_unv} unverified claim"
                       f"{'s' if n_unv != 1 else ''}")
        table[s["name"]] = {
            "One-liner": v("one_liner"),
            "Founding team": team,
            "Problem & product": product,
            "Stage": v("stage"),
            "Geography": " / ".join(x for x in [repo.clean(s.get("geography")), repo.clean(s.get("hq_city"))] if x) or UNKNOWN,
            "Business model": v("business_model"),
            "Traction": traction_text,
            "Growth": growth,
            "Market size": msize,
            "Competitors": comps,
            "Consistency checks": consistency,
            "Funding": funding,
            "Thesis fit": fit["summary"] + ("".join(f"\n• {c['criterion']}: {c['result']} ({c['value']})"
                                                    for c in fit["checks"])),
            "Positive signals": "\n".join(f"• {e['text']}" for e in pos[:4]) or "None recorded",
            "Main risks": "\n".join(f"• {e['text']}" for e in risks[:4]) or "None recorded (not researched ≠ no risk)",
            "Missing information": ", ".join(repo.FIELD_LABELS.get(m, m.title()) for m in missing) or "Nothing key missing",
            "Research": research.freshness(run)["label"],
            "Status / next action": (s.get("status") or "") + (f" → {s['next_action']}" if s.get("next_action") else ""),
        }
    return table
