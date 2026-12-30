"""Deal terms and exit math for a memo, computed here rather than by the AI.

The scout enters a check size, the round's post-money valuation, expected dilution
and three exit values. Ownership, proceeds, MOIC and IRR are plain arithmetic, so
every return figure in a memo can be traced back to an input the scout typed.
All inputs are assumptions and are labelled "(est.)" wherever they appear.
"""
from __future__ import annotations

import json

from . import db

FIELDS = {
    "check": "Our check (USD)",
    "post_money": "Post-money valuation (USD)",
    "round_size": "Round size (USD)",
    "dilution_pct": "Dilution before exit (%)",
    "years": "Years to exit",
    "exit_low": "Exit value, low (USD)",
    "exit_base": "Exit value, expected (USD)",
    "exit_high": "Exit value, high (USD)",
}
DEFAULTS = {"dilution_pct": 50.0, "years": 7.0}


def _key(startup_id: int) -> str:
    return f"deal_terms:{startup_id}"


def get_terms(conn, startup_id: int) -> dict:
    raw = db.get_setting(conn, _key(startup_id))
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    return {k: data.get(k, DEFAULTS.get(k)) for k in FIELDS}


def save_terms(conn, startup_id: int, terms: dict) -> None:
    clean = {}
    for k in FIELDS:
        v = terms.get(k)
        if v in (None, ""):
            continue
        v = float(v)
        if v < 0:
            raise ValueError(f"{FIELDS[k]} cannot be negative.")
        clean[k] = v
    if clean.get("dilution_pct", 0) >= 100:
        raise ValueError("Dilution must be under 100%.")
    db.set_setting(conn, _key(startup_id), json.dumps(clean) if clean else None)


def compute(terms: dict) -> dict:
    """Returns ownership, per-scenario proceeds/MOIC/IRR, and what's still missing."""
    check, post = terms.get("check"), terms.get("post_money")
    out = {"entry_ownership": None, "exit_ownership": None, "scenarios": [], "missing": [],
           "exit_for_10x": None, "years": terms.get("years")}
    if not check:
        out["missing"].append(FIELDS["check"])
    if not post:
        out["missing"].append(FIELDS["post_money"])
    if out["missing"]:
        return out
    entry = check / post
    exit_own = entry * (1 - (terms.get("dilution_pct") or 0) / 100)
    out["entry_ownership"], out["exit_ownership"] = entry, exit_own
    out["exit_for_10x"] = 10 * check / exit_own if exit_own else None
    years = terms.get("years") or 0
    for label, key in (("Low", "exit_low"), ("Expected", "exit_base"), ("High", "exit_high")):
        value = terms.get(key)
        if not value:
            continue
        proceeds = exit_own * value
        moic = proceeds / check
        irr = moic ** (1 / years) - 1 if years > 0 and moic > 0 else None
        out["scenarios"].append({"label": label, "exit": value, "proceeds": proceeds, "moic": moic, "irr": irr})
    if not out["scenarios"]:
        out["missing"].append("at least one exit value")
    return out


def money(v: float | None) -> str:
    if v is None:
        return "–"
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"${v / div:,.1f}{suf}".replace(".0" + suf, suf)
    return f"${v:,.0f}"


def pct(v: float | None, digits: int = 1) -> str:
    return "–" if v is None else f"{v * 100:.{digits}f}%"


def context_lines(conn, startup_id: int) -> list[str]:
    """The scout's deal assumptions and the computed returns, as lines for the memo prompt."""
    terms = get_terms(conn, startup_id)
    if not any(terms.get(k) for k in ("check", "post_money", "exit_base", "exit_low", "exit_high")):
        return ["\nDeal assumptions: none entered by the scout"]
    r = compute(terms)
    lines = ["\nDeal assumptions entered by the scout (assumptions, write them with \"(est.)\"):"]
    for k, label in FIELDS.items():
        v = terms.get(k)
        if v is None or (k in DEFAULTS and not any(terms.get(x) for x in ("check", "post_money"))):
            continue
        if k == "dilution_pct":
            lines.append(f"- {label}: {v:g}% (est.)")
        elif k == "years":
            lines.append(f"- {label}: {v:g} (est.)")
        else:
            lines.append(f"- {label}: {money(v)} (est.)")
    if r["entry_ownership"] is not None:
        lines.append("Computed by ScoutAI from these assumptions:")
        lines.append(f"- Ownership at entry: {pct(r['entry_ownership'], 2)} (est.); after dilution at exit: "
                     f"{pct(r['exit_ownership'], 2)} (est.)")
        if r["exit_for_10x"]:
            lines.append(f"- Exit value needed for a 10x return: {money(r['exit_for_10x'])} (est.)")
        for sc in r["scenarios"]:
            irr = f", IRR {pct(sc['irr'], 0)}" if sc["irr"] is not None else ""
            lines.append(f"- {sc['label']} case: exit {money(sc['exit'])} → proceeds {money(sc['proceeds'])}, "
                         f"MOIC {sc['moic']:.1f}x{irr} over {r['years']:g} years (est.)")
    if r["missing"]:
        lines.append("- Not yet entered: " + ", ".join(r["missing"]))
    return lines
