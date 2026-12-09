"""Startup intelligence: the facts a profile dashboard shows, built deterministically from the record.

Nothing here calls a model or estimates a number. Every value carries its period, evidence type and
source, and anything missing is returned as missing (with a reason), never as zero.
"""
from __future__ import annotations

from . import checks, funding, market, repo, traction

REVENUE_METRICS = ["ARR", "MRR", "Revenue (annual)", "Revenue (quarterly)", "Revenue (monthly)"]
CUSTOMER_METRICS = ["Paying customers", "Customers", "Active users"]
GROWTH_REPORTED = "Revenue growth (reported)"
MONEY_UNITS = set(market.CURRENCIES) | {"CHF", "JPY", "CAD", "AUD", "SEK", "NOK", "DKK", "PLN", "AED", "SAR", "INR"}


def _latest_of(sums: dict, names: list[str]) -> tuple[str, dict] | tuple[None, None]:
    """The metric among `names` whose latest point is the most recent."""
    best = None
    for n in names:
        sm = sums.get(n)
        if sm:
            key = traction._sort_key(sm["latest"]["period"])
            if best is None or key > best[0]:
                best = (key, n, sm)
    return (best[1], best[2]) if best else (None, None)


def fmt_value(value: float | None, unit: str | None) -> str:
    if value is None:
        return "–"
    unit = (unit or "").strip()
    if unit.upper() in MONEY_UNITS:
        return market.fmt_money(value, unit.upper())
    if unit == "%":
        return f"{value:+.0f}%" if abs(value) >= 10 else f"{value:+.1f}%"
    return f"{market.fmt_number(value)} {unit}".strip()


def period_label(period: str | None) -> str:
    if not period:
        return "period not stated"
    g = traction.granularity(period)
    if g == "year":
        return f"FY {period}"
    if g == "quarter":
        y, q = period.split("-Q")
        return f"Q{q} {y}"
    return period


def _field_card(s: dict, meta: dict, field: str, label: str) -> dict | None:
    value = repo.clean(s.get(field))
    if not value:
        return None
    m = meta.get(field, {})
    return {"label": label, "value": value, "sub": "period not stated", "claim": m.get("claim_type"),
            "verified": bool(m.get("verified")), "origin": m.get("origin"), "source": m.get("source_url"),
            "note": "From the profile text", "missing": False, "long": len(value) > 18}


def _missing(label: str, reason: str) -> dict:
    return {"label": label, "value": None, "sub": reason, "missing": True}


def _point_card(label: str, name: str, point: dict, note: str | None = None) -> dict:
    return {"label": label, "value": fmt_value(point["value"], point.get("unit")),
            "sub": f"{name} · {period_label(point['period'])}", "claim": point.get("claim_type"),
            "verified": False, "source": point.get("source_url"), "quote": point.get("evidence_quote"),
            "note": note, "missing": False, "long": False}


def growth_from(sm: dict, name: str) -> dict | None:
    """Growth computed from at least two comparable points of one metric."""
    if not sm or sm["points"] < 2:
        return None
    unit_word = sm["period_word"]
    if sm.get("yoy") is not None:
        value, how = sm["yoy"], "year on year"
    elif sm.get("per_period") is not None:
        value, how = sm["per_period"], f"a {unit_word} on average over {sm['months']} {unit_word}s"
    else:
        return None
    return {"label": "Growth", "value": traction.fmt_pct(value), "sub": f"{name}, {how}",
            "claim": sm["latest"].get("claim_type"), "verified": False, "source": None,
            "note": f"Computed by ScoutAI from {sm['points']} {name} data points "
                    f"({period_label(sm['first']['period'])} → {period_label(sm['latest']['period'])})",
            "missing": False, "long": False}


def metric_cards(conn, s: dict, meta: dict) -> list[dict]:
    sid = s["id"]
    sums = traction.summaries(conn, sid)
    cards = []

    rev_name, rev = _latest_of(sums, REVENUE_METRICS)
    if rev:
        cards.append(_point_card("Revenue / ARR", rev_name, rev["latest"]))
    else:
        cards.append(_field_card(s, meta, "revenue", "Revenue / ARR")
                     or _missing("Revenue / ARR", "No sourced revenue figure yet"))

    growth = growth_from(rev, rev_name) if rev else None
    if not growth:
        cust_name, cust = _latest_of(sums, CUSTOMER_METRICS)
        growth = growth_from(cust, cust_name) if cust else None
    if not growth and GROWTH_REPORTED in sums:
        p = sums[GROWTH_REPORTED]["latest"]
        growth = _point_card("Growth", "Reported growth", p, note="As stated by the source; not computed")
    cards.append(growth or _missing("Growth", "Needs two comparable data points of one metric"))

    cust_name, cust = _latest_of(sums, CUSTOMER_METRICS)
    if cust:
        cards.append(_point_card("Customers", cust_name, cust["latest"]))
    else:
        cards.append(_field_card(s, meta, "customers", "Customers") or _missing("Customers", "No customer count yet"))

    rounds = funding.list_rounds(conn, sid)
    card = _field_card(s, meta, "total_raised", "Total raised")
    if not card and rounds:
        totals = funding.disclosed_totals(rounds)
        disclosed = sum(1 for r in rounds if r.get("amount") is not None)
        if len(totals) == 1:
            (cur, total), = totals.items()
            card = {"label": "Total raised", "value": market.fmt_money(total, cur),
                    "sub": f"{disclosed} of {len(rounds)} round{'s' if len(rounds) != 1 else ''} disclosed",
                    "claim": None, "verified": False, "source": None, "missing": False, "long": False,
                    "note": "Sum of disclosed round amounts only" + (
                        "; undisclosed rounds are not counted" if disclosed < len(rounds) else "")}
        elif len(totals) > 1:
            card = _missing("Total raised", "Rounds are in different currencies; not added up")
        else:
            card = _missing("Total raised", f"{len(rounds)} round{'s' if len(rounds) != 1 else ''}, amounts undisclosed")
    cards.append(card or _missing("Total raised", "No funding information yet"))
    return cards


def snapshot(conn, s: dict) -> dict:
    sid = s["id"]
    found = checks.run_checks(conn, sid)
    positives = repo.list_evidence(conn, sid, "positive")
    risks = repo.list_evidence(conn, sid, "risk")
    questions = repo.list_evidence(conn, sid, "question")
    return {
        "what": repo.clean(s.get("one_liner")) or repo.clean(s.get("description")) or repo.clean(s.get("product")),
        "who": repo.clean(s.get("target_customers")),
        "model": repo.clean(s.get("business_model")),
        "why": positives[:3],
        "why_now": repo.clean(s.get("why_now")),
        "risks": risks[:3],
        "conflicts": [f for f in found if f["level"] == "conflict"],
        "questions": questions[:3],
        "gaps": [f for f in found if f["level"] == "gap"],
        "n_risks": len(risks), "n_questions": len(questions), "n_positives": len(positives),
    }


def timeline(conn, s: dict, meta: dict) -> list[dict]:
    """Dated milestones: founding, funding rounds and recorded events. Undated items are left out."""
    sid = s["id"]
    items = []
    fy = repo.clean(s.get("founded_year"))
    if fy and funding.normalize_date(fy[:4]):
        m = meta.get("founded_year", {})
        items.append({"date": fy[:4], "lane": "Company", "title": "Founded", "claim": m.get("claim_type"),
                      "source": m.get("source_url")})
    for r in funding.list_rounds(conn, sid):
        if r.get("announced"):
            amount = market.fmt_money(r["amount"], r["currency"]) if r.get("amount") is not None else "undisclosed"
            items.append({"date": r["announced"], "lane": "Funding", "title": f"{r['round']} · {amount}",
                          "claim": r.get("claim_type"), "source": r.get("source_url"),
                          "detail": r.get("investors")})
    for e in funding.list_events(conn, sid):
        lane = "Company" if e.get("kind") == "founding" else funding.EVENT_KINDS.get(e.get("kind") or "other", "Other")
        items.append({"date": e["happened"], "lane": lane, "title": e["title"], "claim": e.get("claim_type"),
                      "source": e.get("source_url")})
    return sorted(items, key=lambda i: funding.date_sort_value(i["date"]))


def source_index(conn, sid: int) -> list[dict]:
    """Every source URL with the findings that cite it, most-cited first."""
    index: dict[str, dict] = {}

    def add(url, what):
        if not url or not str(url).lower().startswith(("http://", "https://")):
            return
        entry = index.setdefault(url, {"url": url, "title": None, "note": None, "added_at": None, "supports": []})
        if what and what not in entry["supports"]:
            entry["supports"].append(what)

    for src in repo.list_sources(conn, sid):
        add(src["url"], None)
        index[src["url"]].update({"title": src.get("title"), "note": src.get("note"), "added_at": src.get("added_at"),
                                  "id": src["id"]})
    for field, m in repo.field_meta(conn, sid).items():
        add(m.get("source_url"), repo.FIELD_LABELS.get(field, field))
    for f in repo.list_founders(conn, sid):
        add(f.get("source_url"), f"Founder: {f['name']}")
    for e in repo.list_evidence(conn, sid):
        add(e.get("source_url"), {"positive": "Signal", "risk": "Risk", "question": "Question"}[e["kind"]]
            + f": {e['text'][:60]}")
    for c in market.list_competitors(conn, sid):
        add(c.get("source_url"), f"Competitor: {c['name']}")
    for k, i in market.get_inputs(conn, sid).items():
        add(i.get("source_url"), f"Market: {market.INPUT_LABELS.get(k, k)}")
    for p in traction.list_metrics(conn, sid):
        add(p.get("source_url"), f"{p['metric']} {period_label(p['period'])}")
    for r in funding.list_rounds(conn, sid):
        add(r.get("source_url"), f"Round: {r['round']}")
    for e in funding.list_events(conn, sid):
        add(e.get("source_url"), f"Event: {e['title'][:50]}")
    return sorted(index.values(), key=lambda e: (-len(e["supports"]), repo.domain_of(e["url"]) or ""))
