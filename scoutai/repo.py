"""Startup records, founders, evidence, sources, collections and field provenance."""
from __future__ import annotations

import re
import sqlite3
import uuid
from difflib import SequenceMatcher
from urllib.parse import urlparse

from .db import STARTUP_COLUMNS, now_iso

EDITABLE_FIELDS = [c for c in STARTUP_COLUMNS if c not in {"uid", "created_at", "updated_at", "origin"}]

FIELD_LABELS = {
    "name": "Name",
    "website": "Website",
    "one_liner": "One-liner",
    "description": "Description",
    "sector": "Sector",
    "geography": "Geography",
    "hq_city": "HQ city",
    "stage": "Stage",
    "business_model": "Business model",
    "founded_year": "Founded",
    "product": "Product",
    "target_customers": "Target customers",
    "traction": "Traction",
    "funding_history": "Funding history",
    "total_raised": "Total raised",
    "last_round": "Last round",
    "revenue": "Revenue",
    "customers": "Customers",
    "employees": "Employees",
    "why_now": "Why now",
    "linkedin_url": "LinkedIn",
    "notes": "Notes",
    "tags": "Tags",
    "status": "Status",
    "next_action": "Next action",
    "next_action_due": "Due",
    "last_verified_at": "Last verified",
}

# Fields that a scout needs before a company can be discussed with a partner.
KEY_FIELDS = ["one_liner", "sector", "geography", "stage", "business_model", "product",
              "target_customers", "traction", "funding_history"]

STAGES = ["Pre-seed", "Seed", "Series A", "Series B", "Series C+", "Growth", "Unknown"]


def clean(value):
    if value is None:
        return None
    if isinstance(value, float) and value != value:  # NaN from pandas
        return None
    value = str(value).strip()
    return value or None


def normalize_name(name: str | None) -> str:
    name = (name or "").lower()
    name = re.sub(r"\b(inc|ltd|llc|gmbh|a\.?s|corp|co|limited|technologies|technology|labs)\b\.?", " ", name)
    return re.sub(r"[^a-z0-9]+", "", name)


def domain_of(url: str | None) -> str | None:
    url = clean(url)
    if not url:
        return None
    if "://" not in url:
        url = "https://" + url
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host or None


# --- startups -----------------------------------------------------------------

def create_startup(conn: sqlite3.Connection, data: dict, origin: str = "manual") -> int:
    data = {k: clean(v) for k, v in data.items() if k in EDITABLE_FIELDS}
    if not data.get("name"):
        raise ValueError("A company name is required.")
    data.setdefault("status", "Discovered")
    data["status"] = data["status"] or "Discovered"
    ts = now_iso()
    cols = list(data) + ["uid", "origin", "created_at", "updated_at"]
    vals = list(data.values()) + [uuid.uuid4().hex, origin, ts, ts]
    with conn:
        cur = conn.execute(
            f"INSERT INTO startups ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals
        )
        sid = cur.lastrowid
        conn.execute(
            "INSERT INTO status_events (startup_id, from_status, to_status, note, at) VALUES (?,?,?,?,?)",
            (sid, None, data["status"], f"Added ({origin})", ts),
        )
        for field, value in data.items():
            if value and field not in {"status", "notes", "tags", "next_action", "next_action_due"}:
                _set_meta(conn, sid, field, origin=origin, claim_type="user_note" if origin == "manual" else None,
                          verified=origin == "manual")
    return sid


def get_startup(conn, startup_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM startups WHERE id = ?", (startup_id,)).fetchone()
    return dict(row) if row else None


def list_startups(conn, search: str = "", status: list[str] | None = None, sector: list[str] | None = None,
                  geography: list[str] | None = None, stage: list[str] | None = None,
                  collection_id: int | None = None, tag: str | None = None) -> list[dict]:
    sql = "SELECT s.* FROM startups s"
    where, params = [], []
    if collection_id:
        sql += " JOIN collection_members m ON m.startup_id = s.id AND m.collection_id = ?"
        params.append(collection_id)
    if search:
        like = f"%{search.strip()}%"
        where.append("(s.name LIKE ? OR s.one_liner LIKE ? OR s.description LIKE ? OR s.tags LIKE ? "
                     "OR s.sector LIKE ? OR s.notes LIKE ? OR s.website LIKE ?)")
        params += [like] * 7
    for col, values in (("status", status), ("sector", sector), ("geography", geography), ("stage", stage)):
        if values:
            where.append(f"s.{col} IN ({', '.join('?' * len(values))})")
            params += values
    if tag:
        where.append("(',' || REPLACE(LOWER(s.tags), ' ', '') || ',') LIKE ?")
        params.append(f"%,{tag.lower().replace(' ', '')},%")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY s.updated_at DESC, s.id DESC"
    return [dict(r) for r in conn.execute(sql, params)]


def distinct_values(conn, column: str) -> list[str]:
    assert column in STARTUP_COLUMNS
    return [r[0] for r in conn.execute(
        f"SELECT DISTINCT {column} FROM startups WHERE {column} IS NOT NULL AND {column} != '' ORDER BY 1")]


def all_tags(conn) -> list[str]:
    tags = set()
    for (raw,) in conn.execute("SELECT tags FROM startups WHERE tags IS NOT NULL"):
        tags.update(t.strip() for t in raw.split(",") if t.strip())
    return sorted(tags, key=str.lower)


def update_startup(conn, startup_id: int, changes: dict, origin: str = "manual",
                   claim_type: str | None = "user_note", source_url: str | None = None,
                   verified: bool | None = None) -> list[str]:
    """Update fields; returns the list of fields that actually changed.

    Status changes must go through ``pipeline.set_status`` so history is kept.
    """
    current = get_startup(conn, startup_id)
    if current is None:
        raise KeyError(startup_id)
    changed = {}
    for field, value in changes.items():
        if field not in EDITABLE_FIELDS or field == "status":
            continue
        value = clean(value)
        if value != clean(current.get(field)):
            changed[field] = value
    if not changed:
        return []
    if "name" in changed and not changed["name"]:
        raise ValueError("A company name is required.")
    with conn:
        sets = ", ".join(f"{f} = ?" for f in changed)
        conn.execute(f"UPDATE startups SET {sets}, updated_at = ? WHERE id = ?",
                     [*changed.values(), now_iso(), startup_id])
        for field, value in changed.items():
            if field in {"notes", "tags", "next_action", "next_action_due", "last_verified_at"}:
                continue
            if value is None:
                conn.execute("DELETE FROM field_meta WHERE startup_id=? AND field=?", (startup_id, field))
            else:
                _set_meta(conn, startup_id, field, origin=origin, claim_type=claim_type, source_url=source_url,
                          verified=(origin == "manual") if verified is None else verified)
    return list(changed)


def delete_startup(conn, startup_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM startups WHERE id = ?", (startup_id,))


def mark_verified(conn, startup_id: int) -> None:
    """The user confirms the current record is accurate as of today."""
    ts = now_iso()
    with conn:
        conn.execute("UPDATE startups SET last_verified_at = ?, updated_at = ? WHERE id = ?",
                     (ts[:10], ts, startup_id))
        conn.execute("UPDATE field_meta SET verified = 1, updated_at = ? WHERE startup_id = ?", (ts, startup_id))


def _set_meta(conn, startup_id, field, origin=None, claim_type=None, source_url=None, verified=False):
    conn.execute(
        """INSERT INTO field_meta (startup_id, field, origin, claim_type, source_url, verified, updated_at)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(startup_id, field) DO UPDATE SET origin=excluded.origin, claim_type=excluded.claim_type,
           source_url=excluded.source_url, verified=excluded.verified, updated_at=excluded.updated_at""",
        (startup_id, field, origin, claim_type, source_url, int(bool(verified)), now_iso()),
    )


def field_meta(conn, startup_id: int) -> dict[str, dict]:
    return {r["field"]: dict(r) for r in conn.execute("SELECT * FROM field_meta WHERE startup_id = ?", (startup_id,))}


def missing_fields(startup: dict, founders: list | None = None) -> list[str]:
    missing = [f for f in KEY_FIELDS if not clean(startup.get(f))]
    if founders is not None and not founders:
        missing.insert(0, "founders")
    return missing


def completeness(startup: dict, founders: list | None = None) -> tuple[int, int]:
    total = len(KEY_FIELDS) + (1 if founders is not None else 0)
    return total - len(missing_fields(startup, founders)), total


# --- duplicates ---------------------------------------------------------------

def find_duplicates(conn, name: str | None, website: str | None = None, exclude_id: int | None = None,
                    uid: str | None = None) -> dict:
    """Return {'exact': [...], 'possible': [...]} candidate matches.

    Exact: same uid, same website domain, or same normalized name.
    Possible: similar names (ratio >= 0.85) that need a human decision.
    """
    exact, possible = [], []
    norm = normalize_name(name)
    dom = domain_of(website)
    for row in conn.execute("SELECT id, uid, name, website FROM startups"):
        if exclude_id and row["id"] == exclude_id:
            continue
        r = dict(row)
        if uid and r["uid"] == uid:
            exact.append({**r, "reason": "same record ID"})
        elif dom and domain_of(r["website"]) == dom:
            exact.append({**r, "reason": f"same website ({dom})"})
        elif norm and normalize_name(r["name"]) == norm:
            exact.append({**r, "reason": "same name"})
        elif norm and len(norm) > 3 and SequenceMatcher(None, norm, normalize_name(r["name"])).ratio() >= 0.85:
            possible.append({**r, "reason": "similar name"})
    return {"exact": exact, "possible": possible}


# --- founders / evidence / sources -----------------------------------------------

def list_founders(conn, startup_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM founders WHERE startup_id = ? ORDER BY id", (startup_id,))]


def add_founder(conn, startup_id: int, name: str, role=None, education=None, experience=None,
                profile_url=None, claim_type="user_note", source_url=None) -> int:
    if not clean(name):
        raise ValueError("Founder name is required.")
    with conn:
        cur = conn.execute(
            """INSERT INTO founders (startup_id, name, role, education, experience, profile_url, claim_type,
               source_url, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (startup_id, clean(name), clean(role), clean(education), clean(experience), clean(profile_url),
             claim_type, clean(source_url), now_iso()))
        conn.execute("UPDATE startups SET updated_at=? WHERE id=?", (now_iso(), startup_id))
    return cur.lastrowid


def update_founder(conn, founder_id: int, **fields) -> None:
    allowed = {k: clean(v) for k, v in fields.items() if k in {"name", "role", "education", "experience", "profile_url"}}
    if not allowed:
        return
    with conn:
        conn.execute(f"UPDATE founders SET {', '.join(f'{k}=?' for k in allowed)}, claim_type='user_note' WHERE id=?",
                     [*allowed.values(), founder_id])


def delete_founder(conn, founder_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM founders WHERE id = ?", (founder_id,))


def list_evidence(conn, startup_id: int, kind: str | None = None) -> list[dict]:
    sql, params = "SELECT * FROM evidence WHERE startup_id = ?", [startup_id]
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    return [dict(r) for r in conn.execute(sql + " ORDER BY id", params)]


def add_evidence(conn, startup_id: int, kind: str, text: str, claim_type="user_note", source_url=None,
                 basis=None, follow_up=None) -> int:
    """A positive signal, risk or open question. For risks, `basis` is what the risk rests on and
    `follow_up` the question that would confirm or rule it out."""
    if not clean(text):
        raise ValueError("Text is required.")
    for e in list_evidence(conn, startup_id, kind):
        if normalize_name(e["text"]) == normalize_name(text):
            return e["id"]  # the same finding again (e.g. a second research run)
    with conn:
        cur = conn.execute(
            """INSERT INTO evidence (startup_id, kind, text, claim_type, source_url, basis, follow_up, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (startup_id, kind, clean(text), claim_type, clean(source_url), clean(basis), clean(follow_up),
             now_iso()))
        conn.execute("UPDATE startups SET updated_at=? WHERE id=?", (now_iso(), startup_id))
    return cur.lastrowid


def delete_evidence(conn, evidence_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM evidence WHERE id = ?", (evidence_id,))


def list_sources(conn, startup_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM sources WHERE startup_id = ? ORDER BY id", (startup_id,))]


def add_source(conn, startup_id: int, url: str, title=None, note=None) -> None:
    url = clean(url)
    if not url:
        raise ValueError("URL is required.")
    with conn:
        conn.execute("INSERT OR IGNORE INTO sources (startup_id, url, title, note, added_at) VALUES (?,?,?,?,?)",
                     (startup_id, url, clean(title), clean(note), now_iso()))


def delete_source(conn, source_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))


# --- collections ----------------------------------------------------------------

def list_collections(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT c.*, COUNT(m.startup_id) AS size FROM collections c
           LEFT JOIN collection_members m ON m.collection_id = c.id GROUP BY c.id ORDER BY c.name COLLATE NOCASE""")]


def create_collection(conn, name: str, description: str | None = None) -> int:
    name = clean(name)
    if not name:
        raise ValueError("Collection name is required.")
    if conn.execute("SELECT 1 FROM collections WHERE name = ? COLLATE NOCASE", (name,)).fetchone():
        raise ValueError(f'A collection named "{name}" already exists.')
    with conn:
        cur = conn.execute("INSERT INTO collections (name, description, created_at) VALUES (?,?,?)",
                           (name, clean(description), now_iso()))
    return cur.lastrowid


def rename_collection(conn, collection_id: int, name: str, description: str | None = None) -> None:
    name = clean(name)
    if not name:
        raise ValueError("Collection name is required.")
    clash = conn.execute("SELECT id FROM collections WHERE name = ? COLLATE NOCASE AND id != ?",
                         (name, collection_id)).fetchone()
    if clash:
        raise ValueError(f'A collection named "{name}" already exists.')
    with conn:
        conn.execute("UPDATE collections SET name=?, description=? WHERE id=?", (name, clean(description), collection_id))


def delete_collection(conn, collection_id: int) -> None:
    """Deletes the collection only; its startups stay in the database."""
    with conn:
        conn.execute("DELETE FROM collections WHERE id = ?", (collection_id,))


def add_to_collection(conn, collection_id: int, startup_ids) -> int:
    added = 0
    with conn:
        for sid in startup_ids:
            cur = conn.execute("INSERT OR IGNORE INTO collection_members (collection_id, startup_id, added_at) VALUES (?,?,?)",
                               (collection_id, int(sid), now_iso()))
            added += cur.rowcount
    return added


def remove_from_collection(conn, collection_id: int, startup_ids) -> int:
    removed = 0
    with conn:
        for sid in startup_ids:
            removed += conn.execute("DELETE FROM collection_members WHERE collection_id=? AND startup_id=?",
                                    (collection_id, int(sid))).rowcount
    return removed


def collections_for(conn, startup_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT c.* FROM collections c JOIN collection_members m ON m.collection_id = c.id
           WHERE m.startup_id = ? ORDER BY c.name COLLATE NOCASE""", (startup_id,))]


def collection_members(conn, collection_id: int) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT s.*, m.added_at AS added_to_collection FROM startups s JOIN collection_members m
           ON m.startup_id = s.id WHERE m.collection_id = ? ORDER BY m.added_at DESC""", (collection_id,))]
