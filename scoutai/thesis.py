"""Scouting profiles (investment criteria) and transparent thesis-fit checks.

No numeric score: each criterion is reported as match / no match / unknown,
with the company value that drove it, so missing data is never a "low score".
"""
from __future__ import annotations

from . import repo
from .db import now_iso

CRITERIA = [("sectors", "sector", "Sector"), ("geographies", "geography", "Geography"),
            ("stages", "stage", "Stage"), ("business_models", "business_model", "Business model")]


def _split(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def list_profiles(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM scouting_profiles ORDER BY is_active DESC, name")]


def active_profile(conn) -> dict | None:
    r = conn.execute("SELECT * FROM scouting_profiles WHERE is_active = 1 LIMIT 1").fetchone()
    return dict(r) if r else None


def save_profile(conn, name: str, sectors="", geographies="", stages="", business_models="", notes="",
                 profile_id: int | None = None, make_active: bool = False) -> int:
    if not repo.clean(name):
        raise ValueError("Profile name is required.")
    vals = (repo.clean(name), repo.clean(sectors), repo.clean(geographies), repo.clean(stages),
            repo.clean(business_models), repo.clean(notes))
    with conn:
        if profile_id:
            conn.execute("""UPDATE scouting_profiles SET name=?, sectors=?, geographies=?, stages=?,
                            business_models=?, notes=? WHERE id=?""", (*vals, profile_id))
        else:
            profile_id = conn.execute(
                """INSERT INTO scouting_profiles (name, sectors, geographies, stages, business_models, notes, created_at)
                   VALUES (?,?,?,?,?,?,?)""", (*vals, now_iso())).lastrowid
        if make_active or not conn.execute("SELECT 1 FROM scouting_profiles WHERE is_active=1").fetchone():
            conn.execute("UPDATE scouting_profiles SET is_active = (id = ?)", (profile_id,))
    return profile_id


def set_active(conn, profile_id: int) -> None:
    with conn:
        conn.execute("UPDATE scouting_profiles SET is_active = (id = ?)", (profile_id,))


def delete_profile(conn, profile_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM scouting_profiles WHERE id=?", (profile_id,))


def _matches(value: str, wanted: list[str]) -> bool:
    v = value.lower()
    return any(w.lower() in v or v in w.lower() for w in wanted)


def evaluate_fit(startup: dict, profile: dict | None) -> dict:
    """Returns {'checks': [...], 'matched': n, 'failed': n, 'unknown': n, 'summary': str}."""
    if not profile:
        return {"checks": [], "matched": 0, "failed": 0, "unknown": 0,
                "summary": "No scouting profile set"}
    checks = []
    for key, field, label in CRITERIA:
        wanted = _split(profile.get(key))
        if not wanted:
            continue
        value = repo.clean(startup.get(field))
        if not value or value.lower() == "unknown":
            result = "unknown"
        else:
            result = "match" if _matches(value, wanted) else "no match"
        checks.append({"criterion": label, "wanted": ", ".join(wanted), "value": value or "Unknown",
                       "result": result})
    matched = sum(c["result"] == "match" for c in checks)
    failed = sum(c["result"] == "no match" for c in checks)
    unknown = sum(c["result"] == "unknown" for c in checks)
    known = matched + failed
    if not checks:
        summary = "Profile has no criteria"
    elif known == 0:
        summary = f"Not enough data ({unknown} unknown)"
    else:
        summary = f"Fits {matched} of {known} known criteria" + (f" · {unknown} unknown" if unknown else "")
    return {"checks": checks, "matched": matched, "failed": failed, "unknown": unknown, "summary": summary}
