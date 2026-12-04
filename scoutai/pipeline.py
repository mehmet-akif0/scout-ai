"""Scouting pipeline: statuses, transitions, next actions and the home-screen queues."""
from __future__ import annotations

from datetime import date, timedelta

from . import repo
from .db import LEGACY_STATUS_MAP, now_iso

STATUSES = ["Discovered", "Researching", "Shortlisted", "Contacted", "Pitched", "Passed", "Tracking"]
OPEN_STATUSES = ["Discovered", "Researching", "Shortlisted", "Contacted", "Pitched", "Tracking"]
CLOSED_STATUSES = ["Passed"]

STATUS_HELP = {
    "Discovered": "Found it; not researched yet.",
    "Researching": "Actively filling in the profile.",
    "Shortlisted": "Worth a conversation; prepare outreach.",
    "Contacted": "Outreach sent or call booked.",
    "Pitched": "Presented internally / to a partner.",
    "Passed": "Not pursuing. Record why in notes.",
    "Tracking": "Not now, but keep watching.",
}

STATUS_COLOR = {
    "Discovered": "gray", "Researching": "blue", "Shortlisted": "violet", "Contacted": "orange",
    "Pitched": "green", "Passed": "red", "Tracking": "gray",
}

# Suggested next step after moving into a status (only used when no action is set).
SUGGESTED_ACTION = {
    "Researching": "Fill founders, traction and funding",
    "Shortlisted": "Find a warm intro or contact a founder",
    "Contacted": "Follow up if no reply",
    "Pitched": "Record partner feedback and decision",
}


def normalize_status(value: str | None) -> str:
    raw = (value or "").strip()
    if raw in STATUSES:
        return raw
    return LEGACY_STATUS_MAP.get(raw.lower(), raw or "Discovered")


def set_status(conn, startup_id: int, new_status: str, note: str | None = None) -> bool:
    """Move a startup to ``new_status``. Any move is allowed (scouting is not linear),
    but every change is recorded. Returns False if nothing changed."""
    if new_status not in STATUSES:
        raise ValueError(f"Unknown status: {new_status}")
    s = repo.get_startup(conn, startup_id)
    if s is None:
        raise KeyError(startup_id)
    if s["status"] == new_status:
        return False
    ts = now_iso()
    with conn:
        conn.execute("UPDATE startups SET status=?, updated_at=? WHERE id=?", (new_status, ts, startup_id))
        conn.execute("INSERT INTO status_events (startup_id, from_status, to_status, note, at) VALUES (?,?,?,?,?)",
                     (startup_id, s["status"], new_status, repo.clean(note), ts))
        if new_status == "Passed":
            # A passed company should not keep nagging from the home screen.
            conn.execute("UPDATE startups SET next_action=NULL, next_action_due=NULL WHERE id=?", (startup_id,))
        elif not s.get("next_action") and new_status in SUGGESTED_ACTION:
            conn.execute("UPDATE startups SET next_action=? WHERE id=?", (SUGGESTED_ACTION[new_status], startup_id))
    return True


def status_history(conn, startup_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM status_events WHERE startup_id=? ORDER BY id DESC", (startup_id,))]


def set_next_action(conn, startup_id: int, action: str | None, due: date | str | None) -> None:
    action = repo.clean(action)
    if isinstance(due, date):
        due = due.isoformat()
    due = repo.clean(due)
    if due and not action:
        raise ValueError("Describe the next action before setting a due date.")
    with conn:
        conn.execute("UPDATE startups SET next_action=?, next_action_due=?, updated_at=? WHERE id=?",
                     (action, due, now_iso(), startup_id))


def complete_next_action(conn, startup_id: int) -> None:
    s = repo.get_startup(conn, startup_id)
    if s and s.get("next_action"):
        with conn:
            conn.execute("INSERT INTO status_events (startup_id, from_status, to_status, note, at) VALUES (?,?,?,?,?)",
                         (startup_id, s["status"], s["status"], f"Done: {s['next_action']}", now_iso()))
    set_next_action(conn, startup_id, None, None)


def counts_by_status(conn) -> dict[str, int]:
    counts = {s: 0 for s in STATUSES}
    for row in conn.execute("SELECT status, COUNT(*) n FROM startups GROUP BY status"):
        counts[row["status"] or "Discovered"] = counts.get(row["status"] or "Discovered", 0) + row["n"]
    return counts


# --- home-screen queues -------------------------------------------------------------

def due_actions(conn, today: date | None = None) -> list[dict]:
    today = (today or date.today()).isoformat()
    rows = conn.execute(
        """SELECT * FROM startups WHERE next_action IS NOT NULL AND next_action != ''
           AND next_action_due IS NOT NULL AND next_action_due <= ? AND status != 'Passed'
           ORDER BY next_action_due, name""", (today,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["overdue"] = d["next_action_due"] < today
        out.append(d)
    return out


def upcoming_actions(conn, today: date | None = None, days: int = 7) -> list[dict]:
    today = today or date.today()
    return [dict(r) for r in conn.execute(
        """SELECT * FROM startups WHERE next_action IS NOT NULL AND next_action_due > ? AND next_action_due <= ?
           AND status != 'Passed' ORDER BY next_action_due""",
        (today.isoformat(), (today + timedelta(days=days)).isoformat()))]


def incomplete_research(conn, limit: int = 8) -> list[dict]:
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM startups WHERE status IN ('Discovered','Researching','Shortlisted') ORDER BY updated_at DESC")]
    founder_counts = {r[0]: r[1] for r in conn.execute("SELECT startup_id, COUNT(*) FROM founders GROUP BY startup_id")}
    out = []
    for s in rows:
        founders = [None] * founder_counts.get(s["id"], 0)
        missing = repo.missing_fields(s, founders)
        if missing:
            s["missing"] = missing
            out.append(s)
    # Researching first, then most gaps.
    out.sort(key=lambda s: (s["status"] != "Researching", -len(s["missing"])))
    return out[:limit]


def recently_added(conn, days: int = 14, limit: int = 8) -> list[dict]:
    since = (date.today() - timedelta(days=days)).isoformat()
    return [dict(r) for r in conn.execute(
        "SELECT * FROM startups WHERE created_at >= ? ORDER BY created_at DESC, id DESC LIMIT ?", (since, limit))]


def ready_to_pitch(conn) -> list[dict]:
    """Shortlisted/contacted companies whose key profile is complete enough to pitch."""
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM startups WHERE status IN ('Shortlisted','Contacted') ORDER BY updated_at DESC")]
    out = []
    for s in rows:
        founders = repo.list_founders(conn, s["id"])
        missing = repo.missing_fields(s, founders)
        critical = [m for m in missing if m in {"founders", "one_liner", "product", "traction", "stage"}]
        s["missing"] = missing
        if not critical:
            out.append(s)
    return out
