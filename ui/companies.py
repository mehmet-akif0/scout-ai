"""Company list: search, filter, add, and bulk actions (collections, compare, status, export)."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from scoutai import automation, csv_io, logos, pipeline, repo, research
from scoutai.providers import MODES, estimate_range
from ui.batch import batch_research
from ui.common import PAGES, company_cards, default_provider, flash, get_conn, go_profile


def _link_form(conn):
    provider = default_provider()
    ai_ok, ai_reason = provider.available()
    with st.form("add_from_link", border=False):
        c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
        url = c1.text_input("Website link", placeholder="https://company.com")
        go = c2.form_submit_button("Create profile", type="primary", width="stretch")
        use_ai = st.checkbox(f"Also fill the rest with AI ({estimate_range('link')})", value=ai_ok, disabled=not ai_ok,
                             help=None if ai_ok else ai_reason)
        st.caption("Reads the page's title and description for free. With AI, it also proposes sector, stage, "
                   "product and founders for you to accept." if ai_ok else
                   "Reads the page's title and description for free. Add an API key in .env to also fill the rest with AI.")
    if not go:
        return
    try:
        res = automation.create_from_link(conn, url)
    except ValueError as e:
        st.error(str(e))
        return
    if not res["created"]:
        st.warning(res["note"])
        st.page_link(PAGES["profile"], label=f"Open {res['name']}", query_params={"id": str(res["id"])})
        return
    if use_ai and ai_ok:
        with st.status(f"Reading {res['name']}…", expanded=True) as status:
            st.write("Reading the website and searching. This takes up to a minute.")
            run_id = research.start_research(conn, res["id"], "link", provider)
            run = next(r for r in research.runs_for(conn, res["id"]) if r["id"] == run_id)
            if run["status"] == "failed":
                status.update(label="AI fill failed – the profile was still created", state="error")
                flash(f"Created {res['name']}. AI fill failed: {run['error']}", "⚠️")
            else:
                status.update(label="Done", state="complete")
                flash(f"Created {res['name']}. Review the proposed details on the Research tab.")
    else:
        flash(f"Created {res['name']}." + (f" {res['note']}" if res["note"] else ""))
    go_profile(res["id"])


def _add_form(conn):
    with st.expander("Add a startup", icon=":material/add:", expanded=st.session_state.get("add_open", not conn.execute("SELECT 1 FROM startups LIMIT 1").fetchone())):
        link_tab, manual_tab = st.tabs(["From a link", "Manually"])
        with link_tab:
            _link_form(conn)
        with manual_tab:
            _manual_form(conn)


def _manual_form(conn):
    with st.form("add_startup", clear_on_submit=False):
        c1, c2 = st.columns(2)
        name = c1.text_input("Company name *")
        website = c2.text_input("Website")
        one_liner = st.text_input("One-liner", placeholder="What do they do, for whom?")
        c3, c4, c5 = st.columns(3)
        sector = c3.text_input("Sector")
        geography = c4.text_input("Geography")
        stage = c5.selectbox("Stage", [""] + repo.STAGES)
        create_anyway = st.checkbox("Create even if it looks like a duplicate",
                                    value=False, key="add_force")
        submitted = st.form_submit_button("Add startup", type="primary")
    if submitted:
        st.session_state.add_open = True
        if not name.strip():
            st.error("Enter a company name.")
            return
        dupes = repo.find_duplicates(conn, name, website)
        matches = dupes["exact"] + dupes["possible"]
        if matches and not create_anyway:
            st.warning("This may already be in ScoutAI. Open the existing record, or tick "
                       "“Create even if it looks like a duplicate” and submit again.")
            for m in matches:
                st.page_link(PAGES["profile"], label=f"{m['name']} – {m['reason']}", query_params={"id": str(m["id"])})
            return
        sid = repo.create_startup(conn, {"name": name, "website": website, "one_liner": one_liner,
                                         "sector": sector, "geography": geography, "stage": stage or None})
        st.session_state.add_open = False
        flash(f"Added {name}.")
        go_profile(sid)


def render():
    conn = get_conn()
    st.title("Companies")
    _add_form(conn)

    collections = repo.list_collections(conn)
    coll_by_name = {c["name"]: c["id"] for c in collections}
    c1, c2, c3 = st.columns([2.2, 1.2, 1.2])
    search = c1.text_input("Search", placeholder="Name, one-liner, sector, tag, notes…", label_visibility="collapsed")
    coll_name = c2.selectbox("Collection", ["All companies"] + list(coll_by_name), label_visibility="collapsed")
    linked = st.query_params.get("status")  # set by the stage track on Today
    if linked in pipeline.STATUSES and st.session_state.get("_linked_status") != linked:
        st.session_state["status_filter"] = [linked]
        st.session_state["_linked_status"] = linked
    statuses = c3.multiselect("Status", pipeline.STATUSES, placeholder="Any status", label_visibility="collapsed",
                              key="status_filter")
    with st.expander("More filters"):
        f1, f2, f3, f4, f5 = st.columns(5)
        sectors = f1.multiselect("Sector", repo.distinct_values(conn, "sector"))
        geos = f2.multiselect("Geography", repo.distinct_values(conn, "geography"))
        stages = f3.multiselect("Stage", repo.distinct_values(conn, "stage"))
        tag = f4.selectbox("Tag", [""] + repo.all_tags(conn))
        research_filter = f5.selectbox("Research", ["Any", "Findings to review", "Not researched yet",
                                                    "Researched"])

    coll_id = coll_by_name.get(coll_name)
    rows = repo.list_startups(conn, search=search, status=statuses, sector=sectors, geography=geos, stage=stages,
                              collection_id=coll_id, tag=tag or None)
    total = conn.execute("SELECT COUNT(*) FROM startups").fetchone()[0]
    info = research.research_overview(conn)
    if research_filter == "Findings to review":
        rows = [r for r in rows if (info.get(r["id"]) or {}).get("pending")]
    elif research_filter == "Not researched yet":
        rows = [r for r in rows if not (info.get(r["id"]) or {}).get("last")]
    elif research_filter == "Researched":
        rows = [r for r in rows if (info.get(r["id"]) or {}).get("last")]
    if total == 0:
        st.info("No startups yet. Add one above, or import a CSV from **Import / Export**.")
        return
    if not rows:
        st.info("No companies match these filters.")
        return

    founder_counts = {r[0]: r[1] for r in conn.execute("SELECT startup_id, COUNT(*) FROM founders GROUP BY startup_id")}
    today = date.today().isoformat()
    df = pd.DataFrame([{
        "id": r["id"],
        "Name": r["name"],
        "One-liner": r["one_liner"] or "",
        "Sector": r["sector"] or "",
        "Geography": r["geography"] or "",
        "Stage": r["stage"] or "",
        "Status": r["status"] or "Discovered",
        "Next action": (("⚠ " if r["next_action_due"] and r["next_action_due"] <= today else "") + (r["next_action"] or "")),
        "Due": r["next_action_due"] or "",
        "Profile": "{}/{}".format(*repo.completeness(r, [None] * founder_counts.get(r["id"], 0))),
        "Last research": ((info.get(r["id"]) or {}).get("last") or "")[:10] or "Never",
        "To review": (info.get(r["id"]) or {}).get("pending") or None,
        "Tags": r["tags"] or "",
    } for r in rows])

    k1, k2 = st.columns([3, 1.2], vertical_alignment="center")
    view = k2.segmented_control("View", ["Gallery", "Table"], default="Gallery", key="company_view",
                                label_visibility="collapsed", width="stretch")
    if view != "Table":
        k1.caption(f"{len(rows)} of {total} companies. Switch to Table to select several and act on them.")
        missing = [r for r in rows if logos.needs_lookup(conn, r)][:3]  # a few per visit keeps the page fast
        if missing:
            with st.spinner("Fetching logos from company websites…"):
                for r in missing:
                    logos.ensure_logo(conn, r)
        st.markdown(company_cards(rows, info, logos.get_logos(conn)), unsafe_allow_html=True)
        return
    k1.caption(f"{len(rows)} of {total} companies. Select rows to act on them.")
    event = st.dataframe(
        df, hide_index=True, on_select="rerun", selection_mode="multi-row", key="company_table",
        column_order=[c for c in df.columns if c != "id"],
        column_config={
            "Name": st.column_config.TextColumn(width="medium"),
            "One-liner": st.column_config.TextColumn(width="medium"),
            "Profile": st.column_config.TextColumn(help="Key fields filled in (founders, one-liner, sector, "
                                                         "geography, stage, model, product, customers, traction, funding)"),
            "To review": st.column_config.NumberColumn(help="Research findings waiting for your review", format="%d"),
        },
        height=min(38 * (len(df) + 1) + 4, 560),
    )
    selected = [int(df.iloc[i]["id"]) for i in event.selection.rows]
    if not selected:
        return

    names = ", ".join(df[df["id"].isin(selected)]["Name"].tolist()[:4]) + (" …" if len(selected) > 4 else "")
    with st.container(border=True):
        st.markdown(f"**{len(selected)} selected:** {names}")
        a1, a2, a3, a4, a5 = st.columns(5)
        if len(selected) == 1:
            if a1.button("Open profile", type="primary", icon=":material/open_in_new:", width="stretch"):
                go_profile(selected[0])
        if 2 <= len(selected) <= 4:
            if a1.button("Compare", type="primary", icon=":material/compare_arrows:", width="stretch"):
                st.session_state.compare_ids = selected
                st.switch_page(PAGES["compare"])
        elif len(selected) > 4:
            a1.caption("Select 2–4 to compare.")

        with a2.popover("Add to collection", icon=":material/playlist_add:", width="stretch"):
            target = st.selectbox("Collection", list(coll_by_name) + ["+ New collection…"], key="bulk_coll")
            new_name = st.text_input("New collection name", key="bulk_new_coll") if target == "+ New collection…" else ""
            if st.button("Add", key="bulk_add", type="primary"):
                try:
                    cid = repo.create_collection(conn, new_name) if target == "+ New collection…" else coll_by_name[target]
                    n = repo.add_to_collection(conn, cid, selected)
                    flash(f"Added {n} to {new_name or target}" + (f" ({len(selected) - n} were already in it)" if n < len(selected) else "") + ".")
                    st.rerun()
                except (ValueError, KeyError) as e:
                    st.error(str(e) or "Choose a collection.")

        with a3.popover("Set status", icon=":material/flag:", width="stretch"):
            new_status = st.selectbox("Move to", pipeline.STATUSES, key="bulk_status",
                                      format_func=lambda s: f"{s} – {pipeline.STATUS_HELP[s]}")
            if st.button("Apply", key="bulk_status_apply", type="primary"):
                moved = sum(pipeline.set_status(conn, sid, new_status, "Bulk update") for sid in selected)
                flash(f"Moved {moved} to {new_status}.")
                st.rerun()

        with a5.popover("Research", icon=":material/travel_explore:", width="stretch"):
            batch_research(conn, selected, key="sel_batch")

        if coll_id:
            if a4.button(f"Remove from {coll_name}", icon=":material/playlist_remove:", width="stretch"):
                n = repo.remove_from_collection(conn, coll_id, selected)
                flash(f"Removed {n} from {coll_name}.")
                st.rerun()
        else:
            a4.download_button("Export CSV", csv_io.export_csv(conn, selected), file_name="scoutai-selection.csv",
                               mime="text/csv", icon=":material/download:", width="stretch")
