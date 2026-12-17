"""SQLite connection and safe, idempotent schema migrations.

Migrations only ever ADD tables/columns or backfill values. They never drop
user data. Before upgrading an existing database file we copy it to a
timestamped backup next to the original.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

DEFAULT_DB_PATH = Path(os.environ.get("SCOUTAI_DB", Path(__file__).resolve().parent.parent / "data" / "scoutai.db"))

SCHEMA_VERSION = 8

# Every profile column on `startups`, in display order. Used both for creating
# the table and for adding missing columns to databases made by older versions.
STARTUP_COLUMNS: dict[str, str] = {
    "uid": "TEXT",
    "name": "TEXT NOT NULL DEFAULT ''",
    "website": "TEXT",
    "one_liner": "TEXT",
    "description": "TEXT",
    "sector": "TEXT",
    "geography": "TEXT",
    "hq_city": "TEXT",
    "stage": "TEXT",
    "business_model": "TEXT",
    "founded_year": "TEXT",
    "product": "TEXT",
    "target_customers": "TEXT",
    "traction": "TEXT",
    "funding_history": "TEXT",
    "total_raised": "TEXT",
    "last_round": "TEXT",
    "revenue": "TEXT",
    "customers": "TEXT",
    "employees": "TEXT",
    "why_now": "TEXT",
    "linkedin_url": "TEXT",
    "notes": "TEXT",
    "tags": "TEXT",
    "status": "TEXT",
    "next_action": "TEXT",
    "next_action_due": "TEXT",
    "last_verified_at": "TEXT",
    "origin": "TEXT",
    "created_at": "TEXT",
    "updated_at": "TEXT",
}

TABLES_SQL = """
CREATE TABLE IF NOT EXISTS founders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    role TEXT,
    education TEXT,
    experience TEXT,
    profile_url TEXT,
    claim_type TEXT DEFAULT 'user_note',
    source_url TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    title TEXT,
    note TEXT,
    added_at TEXT,
    UNIQUE(startup_id, url)
);
CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('positive', 'risk', 'question')),
    text TEXT NOT NULL,
    claim_type TEXT DEFAULT 'user_note',
    source_url TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS field_meta (
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    field TEXT NOT NULL,
    origin TEXT,
    claim_type TEXT,
    source_url TEXT,
    verified INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT,
    PRIMARY KEY (startup_id, field)
);
CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS collection_members (
    collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    added_at TEXT,
    PRIMARY KEY (collection_id, startup_id)
);
CREATE TABLE IF NOT EXISTS status_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    from_status TEXT,
    to_status TEXT NOT NULL,
    note TEXT,
    at TEXT
);
CREATE TABLE IF NOT EXISTS scouting_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    sectors TEXT,
    geographies TEXT,
    stages TEXT,
    business_models TEXT,
    notes TEXT,
    is_active INTEGER NOT NULL DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS research_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    mode TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT,
    status TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    summary TEXT,
    error TEXT,
    notes TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    web_searches INTEGER,
    raw_json TEXT
);
CREATE TABLE IF NOT EXISTS research_proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    field TEXT,
    value TEXT,
    payload TEXT,
    claim_type TEXT,
    source_urls TEXT,
    evidence_quote TEXT,
    previous_value TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    decided_at TEXT
);
CREATE TABLE IF NOT EXISTS briefs (
    startup_id INTEGER PRIMARY KEY REFERENCES startups(id) ON DELETE CASCADE,
    content TEXT NOT NULL,
    generated_at TEXT,
    edited_at TEXT
);
CREATE TABLE IF NOT EXISTS competitors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    website TEXT,
    description TEXT,
    difference TEXT,
    claim_type TEXT DEFAULT 'user_note',
    source_url TEXT,
    origin TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS market_inputs (
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT,
    claim_type TEXT,
    source_url TEXT,
    origin TEXT,
    updated_at TEXT,
    PRIMARY KEY (startup_id, key)
);
CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    metric TEXT NOT NULL,
    period TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT,
    claim_type TEXT DEFAULT 'company_reported',
    source_url TEXT,
    created_at TEXT,
    UNIQUE (startup_id, metric, period)
);
CREATE TABLE IF NOT EXISTS funding_rounds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    round TEXT NOT NULL,
    announced TEXT,
    amount REAL,
    currency TEXT,
    investors TEXT,
    claim_type TEXT DEFAULT 'user_note',
    source_url TEXT,
    evidence_quote TEXT,
    origin TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS timeline_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    startup_id INTEGER NOT NULL REFERENCES startups(id) ON DELETE CASCADE,
    happened TEXT NOT NULL,
    title TEXT NOT NULL,
    kind TEXT,
    claim_type TEXT DEFAULT 'user_note',
    source_url TEXT,
    origin TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS logos (
    startup_id INTEGER PRIMARY KEY REFERENCES startups(id) ON DELETE CASCADE,
    domain TEXT,
    data_uri TEXT,
    checked_at TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_rounds_startup ON funding_rounds(startup_id);
CREATE INDEX IF NOT EXISTS idx_events_startup ON timeline_events(startup_id);
CREATE INDEX IF NOT EXISTS idx_competitors_startup ON competitors(startup_id);
CREATE INDEX IF NOT EXISTS idx_startups_status ON startups(status);
CREATE INDEX IF NOT EXISTS idx_runs_startup ON research_runs(startup_id, mode, status);
CREATE INDEX IF NOT EXISTS idx_props_startup ON research_proposals(startup_id, status);
"""

# Columns added to existing tables after they were first released. Added with ALTER TABLE,
# never by recreating the table, so older databases keep every row.
EXTRA_COLUMNS: dict[str, dict[str, str]] = {
    "evidence": {"basis": "TEXT", "follow_up": "TEXT"},
    "competitors": {"target_customers": "TEXT", "business_model": "TEXT", "pricing": "TEXT"},
    "metrics": {"evidence_quote": "TEXT", "origin": "TEXT"},
    "logos": {"note": "TEXT"},
}

# Status names used by earlier versions (or by hand-edited CSVs) mapped onto the
# current pipeline. Unknown values are kept as-is so nothing is silently lost.
LEGACY_STATUS_MAP = {
    "": "Discovered",
    "new": "Discovered",
    "discovered": "Discovered",
    "sourced": "Discovered",
    "to research": "Discovered",
    "researching": "Researching",
    "in research": "Researching",
    "research": "Researching",
    "watchlist": "Tracking",
    "watching": "Tracking",
    "monitor": "Tracking",
    "tracking": "Tracking",
    "shortlist": "Shortlisted",
    "shortlisted": "Shortlisted",
    "contacted": "Contacted",
    "reached out": "Contacted",
    "outreach": "Contacted",
    "pitched": "Pitched",
    "pitch": "Pitched",
    "presented": "Pitched",
    "passed": "Passed",
    "pass": "Passed",
    "rejected": "Passed",
    "declined": "Passed",
}


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def connect(path: str | os.PathLike | None = None) -> sqlite3.Connection:
    """Open (and migrate) the database. ``":memory:"`` is supported for tests."""
    path = str(path or DEFAULT_DB_PATH)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, path)
    return conn


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def _backup(path: str) -> str | None:
    if path == ":memory:" or not Path(path).exists() or Path(path).stat().st_size == 0:
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = f"{path}.backup-{stamp}"
    shutil.copy2(path, dest)
    return dest


def migrate(conn: sqlite3.Connection, path: str = ":memory:") -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= SCHEMA_VERSION:
        return
    has_startups = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='startups'"
    ).fetchone()
    if has_startups:
        _backup(path)

    with conn:
        conn.execute("CREATE TABLE IF NOT EXISTS startups (id INTEGER PRIMARY KEY AUTOINCREMENT)")
        existing = _columns(conn, "startups")
        # Older installs may have used `company_name`/`company` instead of `name`.
        legacy_name = next((c for c in ("company_name", "company", "startup_name") if c in existing), None)
        for col, decl in STARTUP_COLUMNS.items():
            if col not in existing:
                conn.execute(f"ALTER TABLE startups ADD COLUMN {col} {decl}")
        if legacy_name:
            conn.execute(
                f"UPDATE startups SET name = {legacy_name} WHERE (name IS NULL OR name = '') AND {legacy_name} IS NOT NULL"
            )
        conn.executescript(TABLES_SQL)
        for table, cols in EXTRA_COLUMNS.items():
            have = _columns(conn, table)
            for col, decl in cols.items():
                if col not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")

        # Backfill stable identifiers and timestamps.
        for row in conn.execute("SELECT id FROM startups WHERE uid IS NULL OR uid = ''").fetchall():
            conn.execute("UPDATE startups SET uid = ? WHERE id = ?", (uuid.uuid4().hex, row["id"]))
        conn.execute("UPDATE startups SET created_at = ? WHERE created_at IS NULL", (now_iso(),))
        conn.execute("UPDATE startups SET updated_at = created_at WHERE updated_at IS NULL")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_startups_uid ON startups(uid)")

        # Map legacy status names onto the pipeline.
        for row in conn.execute("SELECT id, status FROM startups").fetchall():
            raw = (row["status"] or "").strip()
            mapped = LEGACY_STATUS_MAP.get(raw.lower())
            if mapped and mapped != raw:
                conn.execute("UPDATE startups SET status = ? WHERE id = ?", (mapped, row["id"]))

        # Research that was "running" when an older app version died is interrupted.
        conn.execute(
            "UPDATE research_runs SET status='interrupted', finished_at=? WHERE status='running'",
            (now_iso(),),
        )
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    r = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r and r["value"] is not None else default


def set_setting(conn: sqlite3.Connection, key: str, value: str | None) -> None:
    with conn:
        if value is None:
            conn.execute("DELETE FROM app_settings WHERE key=?", (key,))
        else:
            conn.execute("""INSERT INTO app_settings (key, value, updated_at) VALUES (?,?,?)
                            ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
                         (key, value, now_iso()))
