"""Consistency checks: where the company's claims and the evidence disagree, or rest on thin ground.

Each check returns plain findings; nothing is scored. Levels:
- "conflict": two parts of the record disagree
- "unverified": an important claim rests only on the company's word or an AI guess
- "gap": something a partner will ask about is missing
"""
from __future__ import annotations

from . import funding, market, repo, research, traction

LEVEL_ORDER = {"conflict": 0, "unverified": 1, "gap": 2}

# Profile text field -> traction metrics that measure the same thing.
_SAME_THING = {"customers": ("Paying customers", "Customers"), "employees": ("Headcount", "Employees")}
_TOLERANCE = 0.25


def _finding(level: str, text: str) -> dict:
    return {"level": level, "text": text}


def run_checks(conn, startup_id: int) -> list[dict]:
    s = repo.get_startup(conn, startup_id)
    if not s:
        return []
    meta = repo.field_meta(conn, startup_id)
    out: list[dict] = []
    sums = traction.summaries(conn, startup_id)

    # 1. Profile claims vs recorded traction data.
    for field, metric_names in _SAME_THING.items():
        claimed = market.parse_number(s.get(field))
        metric = next((m for m in metric_names if m in sums), None)
        if claimed is None or not metric:
            continue
        latest = sums[metric]["latest"]
        if latest["value"] and abs(claimed - latest["value"]) / latest["value"] > _TOLERANCE:
            out.append(_finding("conflict", f"{repo.FIELD_LABELS[field]} says “{s[field]}”, but the latest "
                                            f"{metric.lower()} entry ({latest['period']}) is "
                                            f"{market.fmt_number(latest['value'])}."))

    # 2. Research that disagrees with what the scout verified.
    for p in research.pending_proposals(conn, startup_id):
        conflict = research.conflict_for(conn, p)
        if p["kind"] in ("metric", "funding_round") and conflict:
            payload = p.get("payload") or {}
            if p["kind"] == "metric":
                what = f"{payload.get('metric')} for {payload.get('period')}"
                new = f"{market.fmt_number(float(p['value']))} {payload.get('unit') or ''}".strip()
            else:
                what = f"the {payload.get('round')} round amount"
                new = market.fmt_money(payload.get("amount"), payload.get("currency"))
            src = repo.domain_of((p.get("source_urls") or [None])[0]) or "a new source"
            out.append(_finding("conflict", f"Sources disagree on {what}: {src} says {new}, which differs from "
                                            "the recorded value. Review it before relying on either."))
            continue
        if conflict == "verified":
            if p["kind"] == "field":
                label, value, tab = repo.FIELD_LABELS.get(p["field"], p["field"]), p["value"], "Research"
            else:
                label = market.INPUT_LABELS.get(p["field"], p["field"])
                value, tab = market.fmt_number(market.parse_number(p["value"])), "Market & rivals"
            out.append(_finding("conflict", f"Research found a different {label.lower()} (“{value}”) than the "
                                            f"value you entered. Review it in the {tab} tab."))

    # 2b. Stated total raised vs the sum of disclosed rounds (same currency, all amounts disclosed).
    rounds = funding.list_rounds(conn, startup_id)
    claimed_total = market.parse_number(s.get("total_raised"))
    if rounds and claimed_total and all(r.get("amount") is not None for r in rounds):
        totals = funding.disclosed_totals(rounds)
        if len(totals) == 1:
            (cur, total), = totals.items()
            text = str(s.get("total_raised") or "").upper()
            same_cur = cur in text or market.CURRENCIES.get(cur, cur) in str(s.get("total_raised") or "")
            if same_cur and abs(total - claimed_total) / max(total, claimed_total) > 0.15:
                out.append(_finding("conflict", f"Total raised says “{s['total_raised']}”, but the recorded rounds "
                                                f"add up to {market.fmt_money(total, cur)}."))

    # 3. Market size vs revenue.
    inputs = market.get_inputs(conn, startup_id)
    size = market.compute(inputs)
    monthly = next((sums[m] for m in ("Revenue (monthly)", "MRR") if m in sums), None)
    if monthly and size["sam"]:
        latest = monthly["latest"]
        unit = (latest.get("unit") or "").upper()
        if (not unit or unit == size["currency"].upper()) and latest["value"] * 12 > size["sam"]:
            out.append(_finding("conflict", "Annualized revenue is larger than the serviceable market estimate, "
                                            "so at least one market input is probably too low."))

    # 4. Key claims that rest on the company's word or an AI guess.
    for field in ("traction", "customers", "revenue", "total_raised"):
        m = meta.get(field, {})
        if repo.clean(s.get(field)) and not m.get("verified"):
            if m.get("claim_type") == "company_reported":
                out.append(_finding("unverified", f"{repo.FIELD_LABELS[field]} is company-reported only. "
                                                  "Look for an independent source."))
            elif m.get("claim_type") == "ai_interpretation":
                out.append(_finding("unverified", f"{repo.FIELD_LABELS[field]} is an AI interpretation."))
    unsourced = [p for p in traction.list_metrics(conn, startup_id)
                 if p["claim_type"] == "company_reported" and not p.get("source_url")]
    if unsourced:
        out.append(_finding("unverified", f"{len(unsourced)} traction figure{'s' if len(unsourced) != 1 else ''} "
                                          "came from the company without a document or link."))
    for key in ("customers", "price"):
        i = inputs.get(key)
        if i and i.get("origin") == "manual" and not i.get("source_url") and i.get("claim_type") != "user_note":
            out.append(_finding("unverified", f"Market input “{market.INPUT_LABELS[key].lower()}” has no source."))

    # 5. Gaps partners ask about.
    if not market.list_competitors(conn, startup_id):
        out.append(_finding("gap", "No competitors recorded. “No competition” is rarely true."))
    if size["tam"] is None:
        out.append(_finding("gap", "No market size yet: add potential customers and annual price."))
    if not sums and not repo.clean(s.get("traction")):
        out.append(_finding("gap", "No traction recorded."))
    for name, summ in sums.items():
        if summ["points"] >= 2 and summ["gaps"] > 0:
            out.append(_finding("gap", f"{name} has {summ['gaps']} missing month{'s' if summ['gaps'] != 1 else ''} "
                                       "between the first and latest entry."))

    return sorted(out, key=lambda f: LEVEL_ORDER[f["level"]])
