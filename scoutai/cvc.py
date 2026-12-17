"""Corporate VC lens: which parent-company business could pilot a startup, which
portfolio companies it sits next to, and which investors in its rounds the fund
already knows.

Like thesis fit there is no numeric score. Every result names the words in the
record that produced it, and a thin record is reported as "not enough data",
never as a poor fit. The lens is configuration (stored as JSON), so it works for
any corporate fund; a Borusan Ventures preset is included.
"""
from __future__ import annotations

import json
import re

from . import db, funding, repo

SETTING_KEY = "cvc_lens"
TEXT_FIELDS = ["name", "one_liner", "description", "sector", "product", "target_customers", "business_model",
               "why_now", "traction", "customers", "notes", "tags"]
MIN_WORDS = 12  # below this the record is too thin to judge

BORUSAN_PRESET = {
    "name": "Borusan Ventures",
    "parent": "Borusan Group",
    "as_of": "December 2026, public announcements",
    "units": [
        {"name": "Borusan Pipe", "description": "Steel pipe mills in Gemlik (Turkey) and Houston (US)",
         "pilot": "Run it on one mill line: downtime, quality, scrap or OT security",
         "keywords": ["steel", "pipe", "mill", "plant", "factory", "manufactur", "process industr", "refiner",
                      "chemical", "industrial", "downtime", "quality control", "scrap", "metal", "OT security",
                      "SCADA", "PLC", "operational technology", "predictive maintenance"]},
        {"name": "Borusan Cat", "description": "Caterpillar dealer: construction, mining, power systems, rental",
         "pilot": "Equip part of the rental or customer fleet; test with the service team",
         "keywords": ["caterpillar", "heavy equipment", "machine", "fleet", "mining", "construction", "telematics",
                      "fluid", "generator", "power system", "uptime", "spare part", "field service", "rental"]},
        {"name": "Borusan Otomotiv", "description": "BMW, MINI and JLR distributor with a dealer and service network",
         "pilot": "One dealership or service point: sales, after-sales or customer contact",
         "keywords": ["car", "automotive", "auto dealer", "dealership", "vehicle", "after-sales", "aftersales",
                      "diagnos", "service appointment", "used car", "mobility", "CRM"]},
        {"name": "Borusan EnBW Enerji", "description": "Wind and solar generation with battery storage under way",
         "pilot": "Forecasting, trading or asset monitoring on one renewable site",
         "keywords": ["energy", "battery", "storage", "grid", "wind", "solar", "renewable", "hydrogen", "nuclear",
                      "power plant", "utility", "electricity", "lithium", "critical mineral"]},
        {"name": "EV charging (\"5\")", "description": "Borusan's public EV charging network",
         "pilot": "Software or hardware on part of the charging network",
         "keywords": ["EV charging", "charging station", "charger", "electric vehicle", "e-mobility"]},
        {"name": "Borusan Port & Logistics", "description": "Gemlik port and warehouse / supply-chain operations",
         "pilot": "One terminal or warehouse: throughput, robotics or cargo visibility",
         "keywords": ["port", "maritime", "shipping", "container", "cargo", "terminal", "logistic", "warehouse",
                      "robot", "picking", "supply chain", "inventory", "freight"]},
        {"name": "Group procurement & finance", "description": "Shared purchasing, finance and commercial teams",
         "pilot": "One spend category, supplier group or finance workflow across the group",
         "keywords": ["procure", "purchas", "supplier", "sourcing", "invoice", "accounts payable", "payment",
                      "finance", "ERP", "contract", "pricing", "sales team", "commercial"]},
    ],
    "portfolio": [
        {"name": "DC Connected", "year": "2024", "theme": "Mobility AI", "keywords": ["vehicle", "diagnos", "aftersales", "automotive"]},
        {"name": "Beams", "year": "2025", "theme": "Buildings & energy", "keywords": ["renovation", "home", "energy efficiency", "heat pump"]},
        {"name": "Tyba", "year": "2025", "theme": "Energy storage software", "keywords": ["battery", "storage", "grid", "energy trading", "forecast"]},
        {"name": "Everstar", "year": "2025", "theme": "Nuclear", "keywords": ["nuclear", "licensing", "compliance", "regulat"]},
        {"name": "Fourier", "year": "2025", "theme": "Hydrogen", "keywords": ["hydrogen", "electroly", "industrial", "modular"]},
        {"name": "Flai", "year": "2025", "theme": "Mobility AI", "keywords": ["dealership", "auto dealer", "car", "voice", "CRM", "agent"]},
        {"name": "Omen", "year": "2025-26", "theme": "Physical AI", "keywords": ["fluid", "sensor", "machine", "predictive maintenance", "equipment", "data center"]},
        {"name": "Archimetis", "year": "2026", "theme": "Industrial AI", "keywords": ["plant", "process industr", "refiner", "chemical", "oil and gas", "plant operations", "industrial AI", "downtime"]},
        {"name": "Atana Elements", "year": "2026", "theme": "Critical minerals", "keywords": ["lithium", "mineral", "mining", "exploration"]},
        {"name": "Bluecore Energy", "year": "2026", "theme": "Nuclear", "keywords": ["nuclear", "reactor", "maritime", "port", "barge"]},
        {"name": "Magentic", "year": "2026", "theme": "AI agents", "keywords": ["procure", "supply chain", "supplier", "manufactur", "agent"]},
        {"name": "Causa Prima", "year": "2026", "theme": "AI agents", "keywords": ["invoice", "payment", "finance", "agent", "B2B"]},
        {"name": "Project Omega", "year": "2026", "theme": "Nuclear", "keywords": ["nuclear", "fuel", "recycl", "isotope"]},
        {"name": "Lute", "year": "2026", "theme": "Physical AI", "keywords": ["robot", "tactile", "touch", "dexter", "manipulation", "foundation model"]},
        {"name": "Talp", "year": "2026", "theme": "Commercial AI", "keywords": ["simulation", "customer", "pricing", "marketing", "decision"]},
        {"name": "Outlast", "year": "–", "theme": "Circular economy", "keywords": ["scrap", "recycl", "metal", "trading"]},
    ],
    "coinvestors": [
        {"name": "Virta Ventures", "aliases": ["Virta"], "companies": ["Tyba", "Everstar", "Project Omega"]},
        {"name": "MCJ", "aliases": ["MCJ Collective", "MCJ"], "companies": ["Fourier", "Archimetis"],
         "note": "Borusan is also an LP in MCJ"},
        {"name": "LMNT Ventures", "aliases": ["LMNT"], "companies": ["Omen", "Bluecore Energy"]},
        {"name": "Creandum", "aliases": ["Creandum"], "companies": ["Causa Prima"]},
        {"name": "Kfund", "aliases": ["Kfund"], "companies": ["Causa Prima"]},
        {"name": "Base10 Partners", "aliases": ["Base10"], "companies": ["Causa Prima"]},
        {"name": "QED Investors", "aliases": ["QED"], "companies": ["Causa Prima"]},
        {"name": "FJ Labs", "aliases": ["FJ Labs"], "companies": ["Causa Prima"]},
        {"name": "First Round Capital", "aliases": ["First Round"], "companies": ["Flai"]},
        {"name": "Y Combinator", "aliases": ["Y Combinator", "YC"], "companies": ["Flai"]},
        {"name": "Innovation Endeavors", "aliases": ["Innovation Endeavors"], "companies": ["Flai"]},
        {"name": "General Catalyst", "aliases": ["General Catalyst"], "companies": ["Fourier"]},
        {"name": "Paramark Ventures", "aliases": ["Paramark"], "companies": ["Fourier"]},
        {"name": "Airbus Ventures", "aliases": ["Airbus Ventures"], "companies": ["Fourier"]},
        {"name": "Energize Capital", "aliases": ["Energize"], "companies": ["Tyba"]},
        {"name": "Pear VC", "aliases": ["Pear VC", "Pear Ventures"], "companies": ["Tyba"]},
        {"name": "Third Prime", "aliases": ["Third Prime"], "companies": ["Everstar"]},
        {"name": "CRV", "aliases": ["CRV"], "companies": ["Omen"]},
        {"name": "Nava Ventures", "aliases": ["Nava"], "companies": ["Omen"]},
        {"name": "Inspired Capital", "aliases": ["Inspired Capital"], "companies": ["Archimetis"]},
        {"name": "Homebrew", "aliases": ["Homebrew"], "companies": ["Archimetis"]},
        {"name": "Lowercarbon Capital", "aliases": ["Lowercarbon"], "companies": ["Atana Elements"]},
        {"name": "Silverton Partners", "aliases": ["Silverton"], "companies": ["Bluecore Energy"]},
        {"name": "Felicis", "aliases": ["Felicis"], "companies": ["Magentic"]},
        {"name": "Sequoia Capital", "aliases": ["Sequoia"], "companies": ["Magentic"]},
        {"name": "The Westly Group", "aliases": ["Westly"], "companies": ["Magentic"]},
        {"name": "First Momentum Ventures", "aliases": ["First Momentum"], "companies": ["Magentic"]},
        {"name": "B Capital", "aliases": ["B Capital"], "companies": ["Project Omega"]},
        {"name": "Starship Ventures", "aliases": ["Starship"], "companies": ["Project Omega"]},
        {"name": "Mantis Ventures", "aliases": ["Mantis"], "companies": ["Project Omega"]},
        {"name": "OTB Ventures", "aliases": ["OTB"], "companies": ["Lute"]},
        {"name": "FORWARD.one", "aliases": ["FORWARD.one", "Forward One"], "companies": ["Lute"]},
        {"name": "Credo Ventures", "aliases": ["Credo"], "companies": ["Lute"]},
        {"name": "Seedcamp", "aliases": ["Seedcamp"], "companies": ["Lute"]},
        {"name": "Formus Capital", "aliases": ["Formus"], "companies": ["Talp"]},
        {"name": "Venpace", "aliases": ["Venpace"], "companies": ["DC Connected"]},
        {"name": "ETF Partners", "aliases": ["ETF Partners"], "companies": ["Beams"]},
    ],
}


# --- configuration ------------------------------------------------------------------

def get_lens(conn) -> dict | None:
    raw = db.get_setting(conn, SETTING_KEY)
    if not raw:
        return None
    try:
        lens = json.loads(raw)
    except ValueError:
        return None
    return lens if isinstance(lens, dict) and lens.get("units") else None


def save_lens(conn, lens: dict | None) -> None:
    if lens is not None:
        if not repo.clean(lens.get("name")):
            raise ValueError("Give the fund a name.")
        units = [u for u in lens.get("units", []) if repo.clean(u.get("name"))]
        if not units:
            raise ValueError("Add at least one business unit.")
        lens = {**lens, "units": units,
                "portfolio": [p for p in lens.get("portfolio", []) if repo.clean(p.get("name"))],
                "coinvestors": [c for c in lens.get("coinvestors", []) if repo.clean(c.get("name"))]}
    db.set_setting(conn, SETTING_KEY, json.dumps(lens) if lens else None)


def split_words(text) -> list[str]:
    if isinstance(text, list):
        return [repo.clean(t) for t in text if repo.clean(t)]
    return [t.strip() for t in (text or "").split(",") if t.strip()]


# --- evaluation -----------------------------------------------------------------------

def _hits(text: str, keywords: list[str]) -> list[str]:
    """Keywords found at the start of a word. A stem ("manufactur") is shown as the word it matched.
    Short keywords (4 letters or fewer, like "port" or "car") must match a whole word (plural allowed),
    so "port" does not match "portfolio" and "car" does not match "care"."""
    found = []
    for kw in keywords:
        k = kw.strip()
        if not k:
            continue
        tail = r"s?(?![a-z0-9])" if len(k) <= 4 else r"[a-z0-9-]*"
        m = re.search(r"(?<![a-z0-9])" + re.escape(k.lower()) + tail, text)
        if m:
            word = k if m.group(0) == k.lower() else m.group(0)
            if word not in found:
                found.append(word)
    return found


def company_text(conn, startup_id: int) -> str:
    s = repo.get_startup(conn, startup_id) or {}
    parts = [repo.clean(s.get(f)) or "" for f in TEXT_FIELDS]
    parts += [e["text"] for e in repo.list_evidence(conn, startup_id)]
    return " ".join(parts).lower()


def evaluate(conn, startup_id: int, lens: dict | None = None) -> dict | None:
    lens = lens if lens is not None else get_lens(conn)
    if not lens:
        return None
    text = company_text(conn, startup_id)
    enough = len(text.split()) >= MIN_WORDS
    units = []
    for u in lens.get("units", []):
        hits = _hits(text, split_words(u.get("keywords")))
        units.append({"name": u["name"], "description": u.get("description", ""), "pilot": u.get("pilot", ""),
                      "hits": hits, "result": "signal" if hits else ("no signal" if enough else "unknown")})
    units.sort(key=lambda x: -len(x["hits"]))

    s = repo.get_startup(conn, startup_id) or {}
    own = (s.get("name") or "").strip().lower()
    neighbours = []
    for p in lens.get("portfolio", []):
        if p["name"].strip().lower() == own:
            continue
        shared = _hits(text, split_words(p.get("keywords")))
        if shared:
            neighbours.append({"name": p["name"], "theme": p.get("theme", ""), "year": p.get("year", ""),
                               "shared": shared})
    neighbours.sort(key=lambda x: (-len(x["shared"]), -sum(len(w) for w in x["shared"])))

    investor_text = " ".join(
        [r.get("investors") or "" for r in funding.list_rounds(conn, startup_id)]
        + [repo.clean(s.get(f)) or "" for f in ("funding_history", "last_round")]).lower()
    known = []
    for c in lens.get("coinvestors", []):
        aliases = split_words(c.get("aliases")) or [c["name"]]
        others = [x for x in split_words(c.get("companies")) if x.strip().lower() != own]
        if others and any(re.search(r"(?<![a-z0-9])" + re.escape(a.lower()) + r"(?![a-z0-9])", investor_text)
                          for a in aliases):
            known.append({"name": c["name"], "companies": others, "note": c.get("note", "")})

    signal = [u for u in units if u["result"] == "signal"]
    if not enough:
        summary = "Not enough data in the record yet"
    elif signal:
        summary = "Pilot candidates: " + ", ".join(u["name"] for u in signal[:3])
    else:
        summary = f"No {lens.get('parent') or 'parent-company'} business shows a direct signal"
    return {"fund": lens.get("name", ""), "parent": lens.get("parent", ""), "units": units,
            "neighbours": neighbours[:4], "coinvestors": known, "has_investor_data": bool(investor_text.strip()),
            "enough": enough, "summary": summary}


def context_lines(conn, startup_id: int) -> list[str]:
    """The lens result as lines for the memo prompt (all computed by keyword match, not by AI)."""
    fit = evaluate(conn, startup_id)
    if not fit:
        return []
    lines = [f"\nCorporate fit for {fit['fund']} (keyword match computed by ScoutAI; "
             f"parent company: {fit['parent']}): {fit['summary']}"]
    for u in fit["units"]:
        if u["result"] == "signal":
            lines.append(f"- {u['name']} ({u['description']}): matched {', '.join(u['hits'])}. "
                         f"Typical pilot: {u['pilot']}")
    if fit["neighbours"]:
        lines.append("Closest existing portfolio companies: " + "; ".join(
            f"{n['name']} ({n['theme']}, shared: {', '.join(n['shared'])})" for n in fit["neighbours"]))
    if fit["coinvestors"]:
        lines.append("Investors in this company's rounds who already co-invested with the fund: " + "; ".join(
            f"{c['name']} (with the fund in {', '.join(c['companies'])})" for c in fit["coinvestors"]))
    elif fit["has_investor_data"]:
        lines.append("None of the recorded investors has co-invested with the fund before.")
    return lines
