"""Today: what should I work on next?"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import streamlit as st

from scoutai import examples, logos, pipeline, repo, research
from ui.common import (PAGES, company_cards, due_md, facts_chips, flash, get_conn, hero_today, load_samples,
                       profile_link, status_md, unknown_md)


def _empty_state(conn):
    st.markdown(hero_today("Welcome to ScoutAI", date.today().strftime("%A, %d %B %Y"),
                           "Track the startups you're scouting, research them, and prepare them for partner "
                           "discussions.", {}), unsafe_allow_html=True)
    with st.container(border=True):
        st.markdown("#### Get started")
        c1, c2, c3, c4 = st.columns(4)
        c1.page_link(PAGES["companies"], label="Add your first startup", icon=":material/add:")
        c2.page_link(PAGES["data"], label="Import a CSV", icon=":material/upload:")
        if c3.button("Load 3 fictional samples", icon=":material/science:"):
            load_samples(conn)
            flash("Sample startups added. They're tagged “sample” – delete them anytime.")
            st.rerun()
        if c4.button("Load Borusan example deals", icon=":material/description:",
                     help="Flai, Ironloop and HAPTOS with VC case-study memos, deal terms and IC questions"):
            examples.load(conn)
            flash("Flai, Ironloop and HAPTOS added with their memos. They're tagged “example”.")
            st.rerun()


def render():
    conn = get_conn()
    if not conn.execute("SELECT 1 FROM startups LIMIT 1").fetchone():
        _empty_state(conn)
        return

    today = date.today()
    iso = today.isoformat()
    due = pipeline.due_actions(conn, today)
    pending = research.pending_proposals(conn)
    ready = pipeline.ready_to_pitch(conn)
    hour = datetime.now().hour
    greeting = "Good morning" if hour < 12 else ("Good afternoon" if hour < 18 else "Good evening")
    reviewing = len({p["startup_id"] for p in pending})
    bits = [f"{len(due)} follow-up{'s' if len(due) != 1 else ''} due" if due else "Nothing due",
            f"{reviewing} with research to review" if reviewing else None,
            f"{len(ready)} ready to pitch" if ready else None]
    summary = ", ".join(b for b in bits if b) + "."
    st.markdown(hero_today(greeting, today.strftime("%A, %d %B %Y"), summary, pipeline.counts_by_status(conn)),
                unsafe_allow_html=True)

    left, right = st.columns([1.15, 1], gap="large")

    with left:
        st.subheader(f"Due and overdue ({len(due)})")
        if not due:
            st.caption("Nothing due. Set next actions on profiles to plan your week.")
        else:
            with st.container(border=True, key="due_list"):
                for s in due:
                    with st.container(key=f"row_due_{s['id']}"):
                        a, b = st.columns([1.5, 1.4], vertical_alignment="center")
                        with a:
                            profile_link(s)
                            st.markdown(f"{s['next_action']}  {due_md(s['next_action_due'], iso)}")
                        bar = b.container(horizontal=True, horizontal_alignment="right", gap="small")
                        if bar.button("Done", key=f"done_{s['id']}", icon=":material/check:"):
                            pipeline.complete_next_action(conn, s["id"])
                            flash(f"Marked done for {s['name']}.")
                            st.rerun()
                        if bar.button("+3 days", key=f"snooze_{s['id']}", help="Push the due date three days out"):
                            pipeline.set_next_action(conn, s["id"], s["next_action"], today + timedelta(days=3))
                            st.rerun()
        upcoming = pipeline.upcoming_actions(conn, today)
        if upcoming:
            with st.expander(f"Coming up this week ({len(upcoming)})"):
                for s in upcoming:
                    st.markdown(f"**{s['name']}**: {s['next_action']}  {due_md(s['next_action_due'], iso)}")

        incomplete = pipeline.incomplete_research(conn)
        st.subheader(f"Research to finish ({len(incomplete)})")
        if not incomplete:
            st.caption("Every open company has its key fields filled in.")
        for s in incomplete:
            with st.container(key=f"row_inc_{s['id']}"):
                profile_link(s)
                missing = [repo.FIELD_LABELS.get(m, m.title()) for m in s["missing"]]
                st.markdown(f"{status_md(s['status'])} :gray[Missing {', '.join(missing[:5]).lower()}"
                            + (f" and {len(missing) - 5} more" if len(missing) > 5 else "") + "]")

    with right:
        if pending:
            by_company: dict[int, list] = {}
            for p in pending:
                by_company.setdefault(p["startup_id"], []).append(p)
            st.subheader(f"Research to review ({len(by_company)})")
            for sid, items in by_company.items():
                with st.container(key=f"row_rev_{sid}"):
                    profile_link({"id": sid, "name": items[0]["startup_name"]})
                    st.caption(f"{len(items)} proposed update{'s' if len(items) != 1 else ''} waiting in the "
                               "Research tab")

        st.subheader(f"Ready to pitch ({len(ready)})")
        if not ready:
            st.caption("Shortlisted companies appear here once founders, product, traction and stage are filled in.")
        for s in ready:
            with st.container(key=f"row_rdy_{s['id']}"):
                profile_link(s)
                st.markdown(s.get("one_liner") or unknown_md("No one-liner"))
                st.markdown(facts_chips(s))

    recent = pipeline.recently_added(conn)
    st.subheader("Recently added")
    if not recent:
        st.caption("Nothing added in the last two weeks.")
    else:
        st.markdown(company_cards(recent[:8], logos=logos.get_logos(conn)), unsafe_allow_html=True)
