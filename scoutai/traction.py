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


def _index(period: str) -> int:
    y, m = period.split("-")
    return int(y) * 12 + int(m) - 1


def add_metric(conn, startup_id: int, metric: str, period: str, value, unit: str | None = None,
               claim_type: str = "company_reported", source_url: str | None = None) -> None:
    """Records one data point. Re-entering the same metric and month replaces it (it's your own entry)."""
    metric = repo.clean(metric)
    if not metric:
        raise ValueError("Metric name is required.")
    period = normalize_period(period)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError("Value must be a number.")
    if value < 0:
        raise ValueError("Value can't be negative.")
    with conn:
        conn.execute(
            """INSERT INTO metrics (startup_id, metric, period, value, unit, claim_type, source_url, created_at)
               VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(startup_id, metric, period) DO UPDATE SET value=excluded.value,
               unit=excluded.unit, claim_type=excluded.claim_type, source_url=excluded.source_url""",
            (startup_id, metric, period, value, repo.clean(unit), claim_type, repo.clean(source_url), now_iso()))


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


def summarize(points: list[dict]) -> dict | None:
    """Latest value and growth for one metric's points (sorted by period).

    - mom: change vs the immediately preceding month, only if that month exists
    - cmgr: compound monthly growth rate from the first to the latest point
    - yoy: change vs the same month a year earlier, only if it exists
    """
    if not points:
        return None
    pts = sorted(points, key=lambda p: p["period"])
    first, last = pts[0], pts[-1]
    by_index = {_index(p["period"]): p for p in pts}
    li = _index(last["period"])
    span = li - _index(first["period"])

    def change(old, new):
        return (new - old) / old if old else None

    prev = by_index.get(li - 1)
    year_ago = by_index.get(li - 12)
    cmgr = None
    if span >= 1 and first["value"] > 0 and last["value"] > 0:
        cmgr = (last["value"] / first["value"]) ** (1 / span) - 1
    gaps = span + 1 - len(pts)
    return {"latest": last, "first": first, "months": span, "points": len(pts), "gaps": gaps,
            "mom": change(prev["value"], last["value"]) if prev else None,
            "yoy": change(year_ago["value"], last["value"]) if year_ago else None,
            "cmgr": cmgr}


def summaries(conn, startup_id: int) -> dict[str, dict]:
    out: dict[str, list] = {}
    for p in list_metrics(conn, startup_id):
        out.setdefault(p["metric"], []).append(p)
    return {k: summarize(v) for k, v in out.items()}


def fmt_pct(x: float | None) -> str:
    return "?" if x is None else f"{x * 100:+.1f}%"
