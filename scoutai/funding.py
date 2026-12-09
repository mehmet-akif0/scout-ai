"""Funding rounds and dated company events (launches, partnerships, hires).

Everything here is a record of what a source or the scout states. Amounts are
optional: an undisclosed round is stored with amount NULL, never as zero.
"""
from __future__ import annotations

import re

from . import repo
from .db import now_iso

EVENT_KINDS = {"founding": "Founded", "product": "Product", "partnership": "Partnership", "team": "Team",
               "customer": "Customers", "funding": "Funding", "other": "Other"}

_ROUND_ORDER = ["pre-seed", "seed", "seed extension", "series a", "series b", "series c", "series d", "series e"]


def normalize_date(text) -> str | None:
    """'2025-03-14' -> '2025-03-14', '2025-3' -> '2025-03', '2025' -> '2025'. Anything else -> None."""
    text = str(text or "").strip()
    m = re.fullmatch(r"(\d{4})(?:[-/.](\d{1,2})(?:[-/.](\d{1,2}))?)?", text)
    if not m:
        return None
    year = int(m.group(1))
    if not 1900 <= year <= 2100:
        return None
    if not m.group(2):
        return f"{year:04d}"
    month = int(m.group(2))
    if not 1 <= month <= 12:
        return None
    if not m.group(3):
        return f"{year:04d}-{month:02d}"
    day = int(m.group(3))
    if not 1 <= day <= 31:
        return None
    return f"{year:04d}-{month:02d}-{day:02d}"


def date_precision(d: str | None) -> str | None:
    if not d:
        return None
    return {4: "year", 7: "month", 10: "day"}.get(len(d))


def date_sort_value(d: str | None) -> str:
    """Sortable form; a year-only date sorts at its start."""
    if not d:
        return "9999"
    return {4: d + "-01-01", 7: d + "-01"}.get(len(d), d)


def round_rank(name: str | None) -> int:
    n = (name or "").strip().lower()
    return _ROUND_ORDER.index(n) if n in _ROUND_ORDER else len(_ROUND_ORDER)


# --- funding rounds -----------------------------------------------------------------------

def list_rounds(conn, startup_id: int) -> list[dict]:
    rows = [dict(r) for r in conn.execute("SELECT * FROM funding_rounds WHERE startup_id=?", (startup_id,))]
    return sorted(rows, key=lambda r: (date_sort_value(r.get("announced")), round_rank(r["round"])))


def add_round(conn, startup_id: int, round_name: str, announced=None, amount=None, currency=None, investors=None,
              claim_type: str = "user_note", source_url=None, evidence_quote=None, origin: str = "manual") -> int:
    """Adds a round, or fills the blanks of an existing round with the same name and date. Returns its id."""
    round_name = repo.clean(round_name)
    if not round_name:
        raise ValueError("Round name is required.")
    announced_raw = repo.clean(announced)
    announced = normalize_date(announced_raw) if announced_raw else None
    if announced_raw and not announced:
        raise ValueError("Use a date like 2025, 2025-03 or 2025-03-14.")
    if amount in ("", None):
        amount = None
    else:
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            raise ValueError("Amount must be a number, or empty if undisclosed.")
        if amount <= 0 or amount != amount:
            raise ValueError("Amount must be positive, or empty if undisclosed.")
    currency = (repo.clean(currency) or "").upper()[:3] or None
    if amount is not None and not currency:
        raise ValueError("Give the currency of the amount.")
    if isinstance(investors, (list, tuple)):
        investors = ", ".join(i for i in (repo.clean(x) for x in investors) if i)
    values = {"amount": amount, "currency": currency, "investors": repo.clean(investors),
              "source_url": repo.clean(source_url), "evidence_quote": repo.clean(evidence_quote)}
    for r in list_rounds(conn, startup_id):
        if r["round"].strip().lower() == round_name.lower() and (r.get("announced") or None) == announced:
            fill = {k: v for k, v in values.items() if v is not None and r.get(k) in (None, "")}
            if fill:
                with conn:
                    conn.execute(f"UPDATE funding_rounds SET {', '.join(f'{k}=?' for k in fill)} WHERE id=?",
                                 [*fill.values(), r["id"]])
            return r["id"]
    with conn:
        return conn.execute(
            """INSERT INTO funding_rounds (startup_id, round, announced, amount, currency, investors, claim_type,
               source_url, evidence_quote, origin, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (startup_id, round_name, announced, amount, currency, values["investors"], claim_type,
             values["source_url"], values["evidence_quote"], origin, now_iso())).lastrowid


def delete_round(conn, round_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM funding_rounds WHERE id=?", (round_id,))


def disclosed_totals(rounds: list[dict]) -> dict[str, float]:
    """Sum of disclosed amounts per currency. Undisclosed rounds are not counted as zero: callers
    must say the total covers disclosed rounds only."""
    out: dict[str, float] = {}
    for r in rounds:
        if r.get("amount") is not None and r.get("currency"):
            out[r["currency"]] = out.get(r["currency"], 0) + r["amount"]
    return out


# --- dated events ---------------------------------------------------------------------------

def list_events(conn, startup_id: int) -> list[dict]:
    rows = [dict(r) for r in conn.execute("SELECT * FROM timeline_events WHERE startup_id=?", (startup_id,))]
    return sorted(rows, key=lambda r: date_sort_value(r["happened"]))


def add_event(conn, startup_id: int, happened, title: str, kind: str = "other", claim_type: str = "user_note",
              source_url=None, origin: str = "manual") -> int:
    title = repo.clean(title)
    if not title:
        raise ValueError("Describe the event.")
    happened = normalize_date(happened)
    if not happened:
        raise ValueError("Use a date like 2025, 2025-03 or 2025-03-14.")
    kind = kind if kind in EVENT_KINDS else "other"
    for e in list_events(conn, startup_id):
        if e["happened"] == happened and repo.normalize_name(e["title"]) == repo.normalize_name(title):
            return e["id"]
    with conn:
        return conn.execute(
            """INSERT INTO timeline_events (startup_id, happened, title, kind, claim_type, source_url, origin,
               created_at) VALUES (?,?,?,?,?,?,?,?)""",
            (startup_id, happened, title, kind, claim_type, repo.clean(source_url), origin, now_iso())).lastrowid


def delete_event(conn, event_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM timeline_events WHERE id=?", (event_id,))
