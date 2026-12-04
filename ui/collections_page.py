"""Named collections of startups."""
from __future__ import annotations

import streamlit as st

from scoutai import csv_io, repo
from ui.batch import batch_research
from ui.common import PAGES, flash, get_conn, profile_link, status_md


def render():
    conn = get_conn()
    st.title("Collections")
    st.caption("Group companies any way you like – “Research This Week”, “Mobile Gaming”, “Ready for Partner Review”. "
               "A company can be in several collections.")

    with st.form("new_collection", clear_on_submit=True):
        c1, c2, c3 = st.columns([1.3, 2, 0.7], vertical_alignment="bottom")
        name = c1.text_input("New collection")
        desc = c2.text_input("Description (optional)")
        if c3.form_submit_button("Create", type="primary", width="stretch"):
            try:
                repo.create_collection(conn, name, desc)
                flash(f"Created {name}.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))

    collections = repo.list_collections(conn)
    if not collections:
        st.info("No collections yet. Create one above, then add companies from a profile or from the Companies list.")
        return

    for c in collections:
        with st.expander(f"**{c['name']}** · {c['size']} compan{'y' if c['size'] == 1 else 'ies'}",
                         expanded=len(collections) <= 3):
            if c.get("description"):
                st.caption(c["description"])
            members = repo.collection_members(conn, c["id"])
            if not members:
                st.markdown(":gray[_Empty. Add companies from the Companies list (select rows → Add to collection)._]")
            for s in members:
                a, b, d = st.columns([3, 1.2, 0.6], vertical_alignment="center")
                with a:
                    profile_link(s)
                    st.caption(s.get("one_liner") or "")
                b.markdown(status_md(s["status"]))
                if d.button("Remove", key=f"rm_{c['id']}_{s['id']}"):
                    repo.remove_from_collection(conn, c["id"], [s["id"]])
                    st.rerun()
            st.divider()
            x1, x2, x5, x3, x4 = st.columns(5)
            ids = [s["id"] for s in members]
            if 2 <= len(ids) <= 4 and x1.button("Compare all", key=f"cmp_{c['id']}", icon=":material/compare_arrows:"):
                st.session_state.compare_ids = ids
                st.switch_page(PAGES["compare"])
            if ids:
                x2.download_button("Export CSV", csv_io.export_csv(conn, ids), file_name=f"{c['name']}.csv",
                                   mime="text/csv", key=f"exp_{c['id']}", icon=":material/download:")
            if ids:
                with x5.popover("Research all", icon=":material/travel_explore:"):
                    batch_research(conn, ids, key=f"coll_batch_{c['id']}")
            with x3.popover("Rename"):
                new = st.text_input("Name", c["name"], key=f"rn_{c['id']}")
                nd = st.text_input("Description", c.get("description") or "", key=f"rd_{c['id']}")
                if st.button("Save", key=f"rs_{c['id']}", type="primary"):
                    try:
                        repo.rename_collection(conn, c["id"], new, nd)
                        st.rerun()
                    except ValueError as e:
                        st.error(str(e))
            with x4.popover("Delete"):
                st.write("Deletes the collection only. The companies stay in ScoutAI.")
                if st.button("Delete collection", key=f"del_{c['id']}", type="primary"):
                    repo.delete_collection(conn, c["id"])
                    flash(f"Deleted collection {c['name']}.")
                    st.rerun()
