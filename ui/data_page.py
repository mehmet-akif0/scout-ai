"""CSV import (with duplicate review) and export."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from scoutai import csv_io, db, repo
from ui.common import flash, get_conn

KIND_LABEL = {"new": "New", "match": "Already exists", "possible": "Possible duplicate", "invalid": "Invalid"}


def _import(conn):
    st.markdown("#### Import CSV")
    st.caption("Accepts ScoutAI exports and most spreadsheets (headers like Company, Website, Country, Stage, "
               "Status, Founders). Nothing is written until you press Import.")
    up = st.file_uploader("CSV file", type=["csv", "txt"], label_visibility="collapsed")
    if not up:
        return
    try:
        rows, mapping, ignored = csv_io.parse_csv(up.getvalue())
    except Exception as e:  # malformed file
        st.error(f"Could not read this file as CSV ({type(e).__name__}).")
        return
    if "name" not in mapping.values():
        st.error("No company-name column found. Name one column “name” or “Company”.")
        return
    st.caption("Columns: " + ", ".join(f"{h} → {repo.FIELD_LABELS.get(t, t)}" for h, t in mapping.items()))
    if ignored:
        st.warning("Ignored columns (not recognised): " + ", ".join(ignored))
    plan = csv_io.plan_import(conn, rows)
    df = pd.DataFrame([{
        "Row": p["row"] + 1, "Company": p["data"].get("name") or "", "Found": KIND_LABEL[p["kind"]],
        "Matches": p["match"]["name"] if p["match"] else "", "Why": p["reason"],
        "Action": csv_io.IMPORT_ACTIONS[p["action"]],
    } for p in plan])
    counts = df["Found"].value_counts().to_dict()
    st.markdown(" · ".join(f"**{v}** {k.lower()}" for k, v in counts.items()))
    if counts.get("Possible duplicate"):
        st.info("Possible duplicates are set to **Skip**. Change the action if they are different companies.")
    edited = st.data_editor(
        df, hide_index=True, disabled=["Row", "Company", "Found", "Matches", "Why"], key=f"plan_{up.file_id}",
        column_config={"Action": st.column_config.SelectboxColumn(options=list(csv_io.IMPORT_ACTIONS.values()),
                                                                  required=True)})
    reverse = {v: k for k, v in csv_io.IMPORT_ACTIONS.items()}
    for p, action in zip(plan, edited["Action"]):
        p["action"] = reverse[action]
        if p["kind"] == "invalid":
            p["action"] = "skip"
        if p["match"] is None and p["action"] in ("fill_empty", "overwrite"):
            p["action"] = "create"
    st.caption("“Overwrite fields” never replaces values you verified yourself.")
    if st.button("Import", type="primary", icon=":material/upload:"):
        stats = csv_io.apply_import(conn, plan)
        flash(f"Import done: {stats['created']} created, {stats['updated']} updated, {stats['skipped']} skipped.")
        st.rerun()


def _export(conn):
    st.markdown("#### Export")
    total = conn.execute("SELECT COUNT(*) FROM startups").fetchone()[0]
    if not total:
        st.caption("Nothing to export yet.")
        return
    collections = repo.list_collections(conn)
    choice = st.selectbox("What to export", ["All companies"] + [c["name"] for c in collections])
    ids = None if choice == "All companies" else [s["id"] for s in repo.collection_members(
        conn, next(c["id"] for c in collections if c["name"] == choice))]
    st.download_button("Download CSV", csv_io.export_csv(conn, ids), mime="text/csv", icon=":material/download:",
                       file_name=f"scoutai-{choice.lower().replace(' ', '-')}-{date.today()}.csv", type="primary")
    st.caption("The `id` column is a stable record ID. Re-importing the file updates those records instead of "
               "creating duplicates.")
    path = Path(db.DEFAULT_DB_PATH)
    if path.exists():
        st.download_button("Download full database backup (.db)", path.read_bytes(), file_name=f"scoutai-{date.today()}.db",
                           icon=":material/backup:")


def render():
    conn = get_conn()
    st.title("Import / Export")
    c1, c2 = st.columns([1.6, 1], gap="large")
    with c1:
        _import(conn)
    with c2:
        _export(conn)
