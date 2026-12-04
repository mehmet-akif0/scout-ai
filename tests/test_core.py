import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from scoutai import brief, csv_io, db, pipeline, repo, thesis


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    yield c
    c.close()


# --- migrations ---------------------------------------------------------------

def test_migration_preserves_legacy_rows_and_backs_up(tmp_path: Path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE startups (id INTEGER PRIMARY KEY, company_name TEXT, website TEXT, status TEXT, notes TEXT)")
    old.execute("INSERT INTO startups VALUES (1, 'Acme Robotics', 'acme.io', 'Watchlist', 'met at demo day')")
    old.execute("INSERT INTO startups VALUES (2, 'Beta Labs', NULL, 'rejected', NULL)")
    old.commit()
    old.close()

    conn = db.connect(path)
    rows = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM startups")}
    assert rows[1]["name"] == "Acme Robotics" and rows[1]["notes"] == "met at demo day"
    assert rows[1]["company_name"] == "Acme Robotics"  # old column kept, not dropped
    assert rows[1]["status"] == "Tracking" and rows[2]["status"] == "Passed"
    assert rows[1]["uid"] and rows[1]["uid"] != rows[2]["uid"]
    assert list(tmp_path.glob("old.db.backup-*")), "a backup must be written before upgrading"
    uid = rows[1]["uid"]
    conn.close()

    # Re-opening is a no-op: ids stay stable, no second backup.
    conn = db.connect(path)
    assert conn.execute("SELECT uid FROM startups WHERE id=1").fetchone()[0] == uid
    assert len(list(tmp_path.glob("old.db.backup-*"))) == 1


def test_fresh_database_has_current_version(conn):
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION


# --- collections ----------------------------------------------------------------

def test_collection_membership(conn):
    a = repo.create_startup(conn, {"name": "A"})
    b = repo.create_startup(conn, {"name": "B"})
    cid = repo.create_collection(conn, "Turkish Diaspora")
    assert repo.add_to_collection(conn, cid, [a, b]) == 2
    assert repo.add_to_collection(conn, cid, [a]) == 0  # idempotent
    assert {s["name"] for s in repo.list_startups(conn, collection_id=cid)} == {"A", "B"}
    assert [c["name"] for c in repo.collections_for(conn, a)] == ["Turkish Diaspora"]
    repo.remove_from_collection(conn, cid, [a])
    assert [s["name"] for s in repo.collection_members(conn, cid)] == ["B"]
    with pytest.raises(ValueError):
        repo.create_collection(conn, "turkish diaspora")
    repo.delete_collection(conn, cid)
    assert repo.get_startup(conn, b) is not None  # deleting a collection keeps startups


def test_deleting_startup_removes_membership(conn):
    a = repo.create_startup(conn, {"name": "A"})
    cid = repo.create_collection(conn, "X")
    repo.add_to_collection(conn, cid, [a])
    repo.delete_startup(conn, a)
    assert repo.list_collections(conn)[0]["size"] == 0


# --- pipeline -----------------------------------------------------------------------

def test_status_transitions_and_history(conn):
    sid = repo.create_startup(conn, {"name": "A"})
    assert repo.get_startup(conn, sid)["status"] == "Discovered"
    assert pipeline.set_status(conn, sid, "Shortlisted", "strong team")
    assert not pipeline.set_status(conn, sid, "Shortlisted")
    s = repo.get_startup(conn, sid)
    assert s["next_action"] == pipeline.SUGGESTED_ACTION["Shortlisted"]
    hist = pipeline.status_history(conn, sid)
    assert hist[0]["from_status"] == "Discovered" and hist[0]["to_status"] == "Shortlisted"
    with pytest.raises(ValueError):
        pipeline.set_status(conn, sid, "Funded")


def test_passing_clears_next_action(conn):
    sid = repo.create_startup(conn, {"name": "A"})
    pipeline.set_next_action(conn, sid, "Call founder", date.today())
    pipeline.set_status(conn, sid, "Passed")
    assert repo.get_startup(conn, sid)["next_action"] is None
    assert pipeline.due_actions(conn) == []


def test_due_and_overdue_actions(conn):
    today = date(2026, 12, 4)
    a = repo.create_startup(conn, {"name": "Overdue Co"})
    b = repo.create_startup(conn, {"name": "Today Co"})
    c = repo.create_startup(conn, {"name": "Later Co"})
    pipeline.set_next_action(conn, a, "Send deck", today - timedelta(days=2))
    pipeline.set_next_action(conn, b, "Intro call", today)
    pipeline.set_next_action(conn, c, "Check in", today + timedelta(days=3))
    due = pipeline.due_actions(conn, today)
    assert [d["name"] for d in due] == ["Overdue Co", "Today Co"]
    assert due[0]["overdue"] and not due[1]["overdue"]
    assert [d["name"] for d in pipeline.upcoming_actions(conn, today)] == ["Later Co"]
    with pytest.raises(ValueError):
        pipeline.set_next_action(conn, a, "", today)
    pipeline.complete_next_action(conn, a)
    assert repo.get_startup(conn, a)["next_action"] is None


def test_ready_to_pitch_requires_core_profile(conn):
    sid = repo.create_startup(conn, {"name": "A", "one_liner": "x", "product": "y", "traction": "z", "stage": "Seed"})
    pipeline.set_status(conn, sid, "Shortlisted")
    assert pipeline.ready_to_pitch(conn) == []  # no founders yet
    repo.add_founder(conn, sid, "Ayşe Yılmaz", "CEO")
    assert [s["id"] for s in pipeline.ready_to_pitch(conn)] == [sid]


# --- profile / thesis ------------------------------------------------------------------

def test_missing_is_not_negative(conn):
    p = thesis.save_profile(conn, "Core", sectors="Fintech, Gaming", geographies="Turkey", stages="Seed")
    s = {"sector": "Mobile Gaming", "geography": None, "stage": "Series B"}
    fit = thesis.evaluate_fit(s, thesis.active_profile(conn))
    results = {c["criterion"]: c["result"] for c in fit["checks"]}
    assert results == {"Sector": "match", "Geography": "unknown", "Stage": "no match"}
    assert fit["summary"] == "Fits 1 of 2 known criteria · 1 unknown"
    assert thesis.evaluate_fit({}, thesis.active_profile(conn))["summary"].startswith("Not enough data")
    assert p


def test_manual_edits_are_verified_imports_are_not(conn):
    sid = repo.create_startup(conn, {"name": "A", "sector": "Fintech"})
    assert repo.field_meta(conn, sid)["sector"]["verified"] == 1
    sid2 = repo.create_startup(conn, {"name": "B", "sector": "Fintech"}, origin="import")
    assert repo.field_meta(conn, sid2)["sector"]["verified"] == 0


def test_duplicate_detection(conn):
    repo.create_startup(conn, {"name": "Insider Inc.", "website": "https://www.useinsider.com"})
    d = repo.find_duplicates(conn, "Something Else", "useinsider.com/about")
    assert d["exact"] and "website" in d["exact"][0]["reason"]
    assert repo.find_duplicates(conn, "insider", None)["exact"]
    assert repo.find_duplicates(conn, "Insiderr", None)["possible"]
    assert not any(repo.find_duplicates(conn, "Getir", None).values())


# --- briefs and comparison -----------------------------------------------------------------

def test_brief_flags_insufficient_evidence(conn):
    sid = repo.create_startup(conn, {"name": "Thin Co"})
    text = brief.generate_brief(conn, sid)
    assert "Evidence is thin" in text and "Insufficient evidence" in text


def test_brief_cites_sources_and_labels_claims(conn):
    sid = repo.create_startup(conn, {"name": "Rich Co", "one_liner": "Payroll for SMEs"})
    repo.update_startup(conn, sid, {"traction": "1,200 paying SMEs"}, origin="research",
                        claim_type="company_reported", source_url="https://richco.example/about", verified=False)
    repo.add_evidence(conn, sid, "risk", "Regulatory exposure", "sourced_fact", "https://news.example/a")
    text = brief.generate_brief(conn, sid)
    assert "1,200 paying SMEs _(company-reported)_ [1]" in text
    assert "1. https://richco.example/about" in text and "2. https://news.example/a" in text
    brief.save_brief(conn, sid, text + "\nMy edit")
    assert brief.get_brief(conn, sid)["content"].endswith("My edit")


def test_compare_marks_unknown_not_zero(conn):
    a = repo.create_startup(conn, {"name": "A", "stage": "Seed"})
    b = repo.create_startup(conn, {"name": "B"})
    t = brief.compare(conn, [a, b])
    assert set(t) == {"A", "B"}
    assert t["B"]["Stage"] == "Unknown" and t["A"]["Stage"] == "Seed"
    assert set(t["A"]) == set(brief.COMPARE_ROWS)


# --- CSV ------------------------------------------------------------------------------------

def test_csv_round_trip_updates_instead_of_duplicating(conn):
    a = repo.create_startup(conn, {"name": "Acme", "website": "acme.io", "sector": "AI"})
    repo.add_founder(conn, a, "Ali Kaya", "CTO")
    cid = repo.create_collection(conn, "Research This Week")
    repo.add_to_collection(conn, cid, [a])
    exported = csv_io.export_csv(conn)
    assert exported.splitlines()[0].startswith("id,name,website")

    rows, mapping, ignored = csv_io.parse_csv(exported.encode("utf-8"))
    assert not ignored and rows[0]["name"] == "Acme"
    plan = csv_io.plan_import(conn, rows)
    assert plan[0]["kind"] == "match" and plan[0]["action"] == "fill_empty"
    stats = csv_io.apply_import(conn, plan)
    assert stats["created"] == 0
    assert len(repo.list_startups(conn)) == 1
    assert len(repo.list_founders(conn, a)) == 1


def test_csv_import_spreadsheet_headers_and_ambiguous_rows(conn):
    repo.create_startup(conn, {"name": "Papara"})
    data = ("Company Name;Country;Stage;Status;Founders;Collections;Random\n"
            "Paparaa;Turkey;Seed;watching;Ahmed Faruk (CEO);Turkish Diaspora;x\n"
            "Fresh Co;UK;Pre-seed;;;;\n"
            ";;;;;;\n")
    rows, mapping, ignored = csv_io.parse_csv(data)
    assert ignored == ["Random"] and len(rows) == 2
    plan = csv_io.plan_import(conn, rows)
    assert [p["kind"] for p in plan] == ["possible", "new"]
    assert plan[0]["action"] == "skip"  # ambiguous rows need a human decision
    plan[0]["action"] = "create"
    stats = csv_io.apply_import(conn, plan)
    assert stats["created"] == 2
    paparaa = [s for s in repo.list_startups(conn) if s["name"] == "Paparaa"][0]
    assert paparaa["status"] == "Tracking"
    assert repo.list_founders(conn, paparaa["id"])[0]["role"] == "CEO"
    assert repo.collections_for(conn, paparaa["id"])[0]["name"] == "Turkish Diaspora"


def test_import_never_overwrites_verified_value(conn):
    sid = repo.create_startup(conn, {"name": "Acme", "sector": "Robotics"})  # manual → verified
    rows, _, _ = csv_io.parse_csv("name,sector,stage\nAcme,Gaming,Seed\n")
    plan = csv_io.plan_import(conn, rows)
    plan[0]["action"] = "overwrite"
    csv_io.apply_import(conn, plan)
    s = repo.get_startup(conn, sid)
    assert s["sector"] == "Robotics" and s["stage"] == "Seed"
