"""Side-by-side comparison of 2–4 startups."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from scoutai import brief, repo, thesis
from ui.common import PAGES, get_conn


def render():
    conn = get_conn()
    st.title("Compare")
    rows = repo.list_startups(conn)
    if len(rows) < 2:
        st.info("Add at least two startups to compare them.")
        st.page_link(PAGES["companies"], label="Go to Companies", icon=":material/apartment:")
        return
    by_id = {r["id"]: r for r in rows}
    default = [i for i in st.session_state.get("compare_ids", []) if i in by_id][:4]
    chosen = st.multiselect("Companies (2–4)", list(by_id), default=default, max_selections=4,
                            format_func=lambda i: by_id[i]["name"], placeholder="Choose 2 to 4 companies")
    st.session_state.compare_ids = chosen
    if len(chosen) < 2:
        st.caption("Tip: select rows on the Companies page or use “Compare all” on a collection.")
        return

    profile = thesis.active_profile(conn)
    st.caption(("Thesis fit uses your active scouting profile “" + profile["name"] + "”. ") if profile else
               "No scouting profile set – thesis fit is skipped. ")
    st.caption("“Unknown” means not yet researched; it is not counted against a company. No scores are invented.")
    table = brief.compare(conn, chosen)
    df = pd.DataFrame(table).reindex(brief.COMPARE_ROWS)
    st.table(df)
    st.download_button("Download comparison (CSV)", df.to_csv().encode("utf-8"), file_name="scoutai-comparison.csv",
                       mime="text/csv", icon=":material/download:")
    cols = st.columns(len(chosen))
    for col, sid in zip(cols, chosen):
        col.page_link(PAGES["profile"], label=f"Open {by_id[sid]['name']}", query_params={"id": str(sid)},
                      icon=":material/open_in_new:")
