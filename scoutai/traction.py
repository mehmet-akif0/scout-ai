"""Traction metrics over time, and growth computed from them (no AI)."""
from __future__ import annotations

import re

from . import repo
from .db import now_iso

COMMON_METRICS = ["Revenue (monthly)", "MRR", "GMV (monthly)", "Paying customers", "Active users", "Downloads",
                  "Headcount"]
MONEY_METRICS = {"Revenue (monthly)", "MRR", "GMV (monthly)"}


def normalize_period(text: str) -> str:
    """'2026-3', '2026/03', '03/2026', '3.2026' -> '2026-03'."""
    text = (text or "").strip()
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})", text) or None
    if m:
        year, month = int(m.group(1)), int(m.group(2))
    else:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{4})", text)
        if not m:
            raise ValueError("Use a month like 2026-03.")
        year, month = int(m.group(2)), int(m.group(1))
    if not 1 <= month <= 12 or not 1990 <= year <= 2100:
        raise ValueError("Use a month like 2026-03.")
    return f"{year:04d}-{month:02d}"


def normalize_any_period(text) -> tuple[str, str]:
    """A month ('2026-03'), quarter ('2026-Q1') or year ('2025'). Returns (period, granularity).

    A full date ('2026-03-15') is kept as its month. Anything else raises ValueError."""
    text = str(text or "").strip()
    m = re.fullmatch(r"(\d{4})", text)
    if m and 1990 <= int(text) <= 2100:
        return text, "year"
    m = re.fullmatch(r"(\d{4})\s*[-/ ]?\s*[Qq]([1-4])", text) or re.fullmatch(r"[Qq]([1-4])\s*[-/ ]?\s*(\d{4})", text)
    if m:
        year, q = (m.group(1), m.group(2)) if len(m.group(1)) == 4 else (m.group(2), m.group(1))
        if 1990 <= int(year) <= 2100:
            return f"{year}-Q{q}", "quarter"
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        text = f"{m.group(1)}-{m.group(2)}"
    return normalize_period(text), "month"


def granularity(period: str) -> str:
    if re.fullmatch(r"\d{4}", period or ""):
        return "year"
    if "-Q" in (period or ""):
        return "quarter"
    return "month"


PERIOD_WORD = {"month": "month", "quarter": "quarter", "year": "year"}
_PER_YEAR = {"month": 12, "quarter": 4, "year": 1}


def _index(period: str) -> int:
    g = granularity(period)
    if g == "year":
        return int(period)
    if g == "quarter":
        y, q = period.split("-Q")
        return int(y) * 4 + int(q) - 1
    y, m = period.split("-")
    return int(y) * 12 + int(m) - 1


def add_metric(conn, startup_id: int, metric: str, period: str, value, unit: str | None = None,
               claim_type: str = "company_reported", source_url: str | None = None,
               evidence_quote: str | None = None, origin: str = "manual") -> None:
    """Records one data point. Re-entering the same metric and period replaces it."""
    metric = repo.clean(metric)
    if not metric:
        raise ValueError("Metric name is required.")
    period, _ = normalize_any_period(period)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError("Value must be a number.")
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError("Value must be a number.")
    if value < 0 and (repo.clean(unit) or "") != "%":
        raise ValueError("Value can't be negative.")
    with conn:
        conn.execute(
            """INSERT INTO metrics (startup_id, metric, period, value, unit, claim_type, source_url, evidence_quote,
               origin, created_at) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(startup_id, metric, period) DO UPDATE SET
               value=excluded.value, unit=excluded.unit, claim_type=excluded.claim_type,
               source_url=excluded.source_url, evidence_quote=excluded.evidence_quote, origin=excluded.origin""",
            (startup_id, metric, period, value, repo.clean(unit), claim_type, repo.clean(source_url),
             repo.clean(evidence_quote), origin, now_iso()))


def get_metric(conn, startup_id: int, metric: str, period: str) -> dict | None:
    row = conn.execute("SELECT * FROM metrics WHERE startup_id=? AND metric=? AND period=?",
                       (startup_id, metric, period)).fetchone()
    return dict(row) if row else None


def list_metrics(conn, startup_id: int, metric: str | None = None) -> list[dict]:
    sql, params = "SELECT * FROM metrics WHERE startup_id=?", [startup_id]
    if metric:
        sql += " AND metric=?"
        params.append(metric)
    return [dict(r) for r in conn.execute(sql + " ORDER BY metric, period", params)]


def metric_names(conn, startup_id: int) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT metric FROM metrics WHERE startup_id=? ORDER BY metric",
                                       (startup_id,))]


def delete_metric(conn, metric_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM metrics WHERE id=?", (metric_id,))


def comparable(points: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split one metric's points into those comparable with the latest point (same period
    granularity and same unit) and the rest. Growth is only ever computed on the first list."""
    if not points:
        return [], []
    pts = list(points)
    last = max(pts, key=lambda p: _sort_key(p["period"]))
    g, unit = granularity(last["period"]), (last.get("unit") or "").strip().upper()
    def unit_ok(p):  # an entry without a unit is assumed to use the same unit
        u = (p.get("unit") or "").strip().upper()
        return not u or not unit or u == unit
    same = [p for p in pts if granularity(p["period"]) == g and unit_ok(p)]
    other = [p for p in pts if p not in same]
    return sorted(same, key=lambda p: _index(p["period"])), other


def _sort_key(period: str) -> float:
    """Chronological position in years, so months, quarters and years can be ordered together."""
    g = granularity(period)
    return _index(period) / _PER_YEAR[g] + (1 / _PER_YEAR[g])  # end of the period


def summarize(points: list[dict]) -> dict | None:
    """Latest value and growth for one metric's comparable points.

    - mom: change vs the immediately preceding month, only if that month exists
    - pop: change vs the immediately preceding period (month, quarter or year), only if it exists
    - cmgr: compound monthly growth rate from the first to the latest point (monthly data only)
    - per_period: compound growth per period for any granularity
    - yoy: change vs the same period a year earlier, only if it exists
    Points with another granularity or unit than the latest are left out and counted in `excluded`.
    """
    if not points:
        return None
    pts, other = comparable(points)
    first, last = pts[0], pts[-1]
    g = granularity(last["period"])
    by_index = {_index(p["period"]): p for p in pts}
    li = _index(last["period"])
    span = li - _index(first["period"])

    def change(old, new):
        return (new - old) / old if old else None

    prev = by_index.get(li - 1)
    year_ago = by_index.get(li - _PER_YEAR[g])
    per_period = None
    if span >= 1 and first["value"] > 0 and last["value"] > 0:
        per_period = (last["value"] / first["value"]) ** (1 / span) - 1
    gaps = span + 1 - len(pts)
    pop = change(prev["value"], last["value"]) if prev else None
    return {"latest": last, "first": first, "months": span, "points": len(pts), "gaps": gaps,
            "granularity": g, "period_word": PERIOD_WORD[g], "series": pts, "excluded": other,
            "mom": pop if g == "month" else None, "pop": pop,
            "yoy": change(year_ago["value"], last["value"]) if year_ago else None,
            "cmgr": per_period if g == "month" else None, "per_period": per_period}


def summaries(conn, startup_id: int) -> dict[str, dict]:
    out: dict[str, list] = {}
    for p in list_metrics(conn, startup_id):
        out.setdefault(p["metric"], []).append(p)
    return {k: summarize(v) for k, v in out.items()}


def fmt_pct(x: float | None) -> str:
    return "?" if x is None else f"{x * 100:+.1f}%"
