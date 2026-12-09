"""Competitors and bottom-up market sizing.

Market size is computed, never generated: TAM = potential customers x annual
price per customer; SAM and SOM apply the scout's own percentage assumptions.
Every input keeps its basis (sourced, company-reported, AI-proposed, the
scout's assumption) and source link, so the result can be traced.
"""
from __future__ import annotations

import re

from . import repo
from .db import now_iso

INPUT_LABELS = {
    "customer_label": "Who the customers are",
    "customers": "Potential customers",
    "price": "Annual price per customer",
    "currency": "Currency",
    "serviceable_pct": "Serviceable share (%)",
    "obtainable_pct": "Obtainable share (%)",
}
NUMERIC_INPUTS = {"customers", "price", "serviceable_pct", "obtainable_pct"}
PCT_INPUTS = {"serviceable_pct", "obtainable_pct"}
CURRENCIES = {"USD": "$", "EUR": "€", "TRY": "₺", "GBP": "£"}

_SUFFIX = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
_NUMBER = re.compile(r"(\d[\d.,]*)\s*(thousand|million|billion|mn|bn|k|m|b)?\b", re.I)


def parse_number(text) -> float | None:
    """'1,200' -> 1200, '3.5M' -> 3500000, '₺450' -> 450, '12%' -> 12. Returns None if no number."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = _NUMBER.search(str(text).replace(" ", " "))
    if not m:
        return None
    raw, suffix = m.group(1).rstrip(".,"), (m.group(2) or "").lower()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", raw):  # 1.200.000 style thousands separators
        raw = raw.replace(".", "")
    elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", raw) or "," in raw and "." in raw:
        raw = raw.replace(",", "")
    elif re.fullmatch(r"\d+,\d{1,2}", raw):  # decimal comma: 2,5
        raw = raw.replace(",", ".")
    else:
        raw = raw.replace(",", "")
    try:
        value = float(raw)
    except ValueError:
        return None
    return value * _SUFFIX.get(suffix, 1)


def fmt_number(v: float | None) -> str:
    if v is None:
        return "?"
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= size:
            text = f"{v / size:.1f}".rstrip("0").rstrip(".")
            return f"{text}{unit}"
    return f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"


def fmt_money(v: float | None, currency: str | None) -> str:
    if v is None:
        return "?"
    sym = CURRENCIES.get((currency or "USD").upper())
    return f"{sym}{fmt_number(v)}" if sym else f"{fmt_number(v)} {currency}"


# --- market inputs ----------------------------------------------------------------------

def get_inputs(conn, startup_id: int) -> dict[str, dict]:
    return {r["key"]: dict(r) for r in conn.execute("SELECT * FROM market_inputs WHERE startup_id=?", (startup_id,))}


def set_input(conn, startup_id: int, key: str, value, claim_type: str | None = "user_note",
              source_url: str | None = None, origin: str = "manual") -> None:
    if key not in INPUT_LABELS:
        raise ValueError(f"Unknown market input: {key}")
    value = repo.clean(value)
    if value is None:
        clear_input(conn, startup_id, key)
        return
    if key in NUMERIC_INPUTS:
        n = parse_number(value)
        if n is None or n < 0:
            raise ValueError(f"{INPUT_LABELS[key]} must be a positive number.")
        if key in PCT_INPUTS and n > 100:
            raise ValueError(f"{INPUT_LABELS[key]} must be between 0 and 100.")
        value = f"{n:g}" if n < 1e15 else str(n)
    if key == "currency":
        value = value.upper()
    with conn:
        conn.execute(
            """INSERT INTO market_inputs (startup_id, key, value, claim_type, source_url, origin, updated_at)
               VALUES (?,?,?,?,?,?,?) ON CONFLICT(startup_id, key) DO UPDATE SET value=excluded.value,
               claim_type=excluded.claim_type, source_url=excluded.source_url, origin=excluded.origin,
               updated_at=excluded.updated_at""",
            (startup_id, key, value, claim_type, repo.clean(source_url), origin, now_iso()))


def clear_input(conn, startup_id: int, key: str) -> None:
    with conn:
        conn.execute("DELETE FROM market_inputs WHERE startup_id=? AND key=?", (startup_id, key))


def compute(inputs: dict[str, dict]) -> dict:
    """TAM/SAM/SOM from the stored inputs. Missing inputs give None, never a guess."""
    def num(k):
        return parse_number(inputs.get(k, {}).get("value")) if k in inputs else None

    customers, price = num("customers"), num("price")
    serv, obt = num("serviceable_pct"), num("obtainable_pct")
    tam = customers * price if customers is not None and price is not None else None
    sam = tam * serv / 100 if tam is not None and serv is not None else None
    som = sam * obt / 100 if sam is not None and obt is not None else None
    missing = [INPUT_LABELS[k] for k in ("customers", "price", "serviceable_pct", "obtainable_pct") if num(k) is None]
    return {"tam": tam, "sam": sam, "som": som, "missing": missing,
            "currency": (inputs.get("currency") or {}).get("value") or "USD",
            "customer_label": (inputs.get("customer_label") or {}).get("value")}


# --- competitors --------------------------------------------------------------------------

def list_competitors(conn, startup_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM competitors WHERE startup_id=? ORDER BY name COLLATE NOCASE",
                                          (startup_id,))]


def add_competitor(conn, startup_id: int, name: str, website: str | None = None, description: str | None = None,
                   difference: str | None = None, claim_type: str = "user_note", source_url: str | None = None,
                   origin: str = "manual", target_customers: str | None = None, business_model: str | None = None,
                   pricing: str | None = None) -> int:
    """Adds a competitor, or fills the blanks of an existing one with the same name. Returns its id."""
    name = repo.clean(name)
    if not name:
        raise ValueError("Competitor name is required.")
    values = {"website": repo.clean(website), "description": repo.clean(description),
              "difference": repo.clean(difference), "source_url": repo.clean(source_url),
              "target_customers": repo.clean(target_customers), "business_model": repo.clean(business_model),
              "pricing": repo.clean(pricing)}
    key = repo.normalize_name(name)
    for c in list_competitors(conn, startup_id):
        if repo.normalize_name(c["name"]) == key:
            fill = {k: v for k, v in values.items() if v and not c.get(k)}
            if fill:
                with conn:
                    conn.execute(f"UPDATE competitors SET {', '.join(f'{k}=?' for k in fill)} WHERE id=?",
                                 [*fill.values(), c["id"]])
            return c["id"]
    with conn:
        return conn.execute(
            """INSERT INTO competitors (startup_id, name, website, description, difference, claim_type, source_url,
               origin, target_customers, business_model, pricing, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (startup_id, name, values["website"], values["description"], values["difference"], claim_type,
             values["source_url"], origin, values["target_customers"], values["business_model"], values["pricing"],
             now_iso())).lastrowid


def update_competitor(conn, competitor_id: int, **fields) -> None:
    allowed = {k: repo.clean(v) for k, v in fields.items() if k in {"name", "website", "description", "difference",
                                                                       "source_url", "target_customers",
                                                                       "business_model", "pricing"}}
    if "name" in allowed and not allowed["name"]:
        raise ValueError("Competitor name is required.")
    if allowed:
        # The scout edited it, so it is now their own judgement.
        with conn:
            conn.execute(f"UPDATE competitors SET {', '.join(f'{k}=?' for k in allowed)}, claim_type='user_note' "
                         "WHERE id=?", [*allowed.values(), competitor_id])


def delete_competitor(conn, competitor_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM competitors WHERE id=?", (competitor_id,))
