"""Scouting profiles (investment criteria) and AI research setup."""
from __future__ import annotations

import streamlit as st

from scoutai import db, thesis
from ui.common import default_provider, flash, get_conn


def _profile_form(conn, p: dict | None):
    key = p["id"] if p else "new"
    with st.form(f"profile_{key}", clear_on_submit=p is None):
        name = st.text_input("Profile name *", p["name"] if p else "", placeholder="e.g. Fund II core thesis")
        c1, c2 = st.columns(2)
        sectors = c1.text_input("Sectors", (p or {}).get("sectors") or "", placeholder="Fintech, Gaming, B2B SaaS")
        geos = c2.text_input("Geographies", (p or {}).get("geographies") or "", placeholder="Turkey, Turkish diaspora, CEE")
        stages = c1.text_input("Stages", (p or {}).get("stages") or "", placeholder="Pre-seed, Seed")
        models = c2.text_input("Business models", (p or {}).get("business_models") or "", placeholder="B2B SaaS, Marketplace")
        notes = st.text_area("Other notes on the thesis", (p or {}).get("notes") or "", height=80)
        st.caption("Comma-separated. A company matches a criterion if its value contains any of these words.")
        if st.form_submit_button("Save profile" if p else "Create profile", type="primary"):
            try:
                thesis.save_profile(conn, name, sectors, geos, stages, models, notes, profile_id=p["id"] if p else None)
                flash("Scouting profile saved.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))


def render():
    conn = get_conn()
    st.title("Settings")

    st.markdown("#### Scouting profiles")
    st.caption("Your investment criteria. The active profile drives thesis fit on profiles, comparisons and briefs. "
               "Missing company data shows as unknown, never as a mismatch.")
    profiles = thesis.list_profiles(conn)
    for p in profiles:
        title = f"{'★ ' if p['is_active'] else ''}{p['name']}" + (" (active)" if p["is_active"] else "")
        with st.expander(title):
            _profile_form(conn, p)
            a, b = st.columns(2)
            if not p["is_active"] and a.button("Make active", key=f"act_{p['id']}"):
                thesis.set_active(conn, p["id"])
                st.rerun()
            if b.button("Delete profile", key=f"delp_{p['id']}"):
                thesis.delete_profile(conn, p["id"])
                st.rerun()
    with st.expander("New scouting profile", expanded=not profiles, icon=":material/add:"):
        _profile_form(conn, None)

    st.markdown("#### AI research")
    provider = default_provider()
    ok, reason = provider.available()
    if ok:
        st.success(f"Ready · provider: {provider.name} · model: `{getattr(provider, 'model', '?')}`", icon=":material/check_circle:")
    else:
        st.warning(reason, icon=":material/key:")
    st.markdown(
        "- Research runs **only** when you press *Start* on a profile's Research tab – never on page load.\n"
        "- A repeat run within 14 days needs explicit confirmation; results are reused instead.\n"
        "- Findings are proposals: you accept or reject each one. Fields you verified are protected.\n"
        "- Money, customer counts and founder credentials without a source are discarded, not guessed.\n"
        "- Set `ANTHROPIC_API_KEY` in your environment or a `.env` file next to `app.py`. "
        "Optional: `SCOUTAI_MODEL` to choose a different Claude model. The key is never displayed or logged.\n"
        "- On a public deployment (`SCOUTAI_PUBLIC_DEMO=1`), live research is turned on per browser session "
        "from the sidebar: with the access code (`SCOUTAI_ACCESS_CODE`, uses the server's key) or with the "
        "visitor's own key.")

    st.markdown("#### Data")
    st.caption(f"Database: `{db.DEFAULT_DB_PATH}` · schema v{db.SCHEMA_VERSION}. Before any schema upgrade a "
               "timestamped `.backup-…` copy is written next to it.")
