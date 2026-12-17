"""Scouting profiles (investment criteria) and AI research setup."""
from __future__ import annotations

import streamlit as st

from scoutai import cvc, db, examples, thesis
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

    _lens(conn)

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


def _table(rows: list[dict], cols: list[str]) -> list[dict]:
    out = []
    for r in rows:
        row = {}
        for c in cols:
            v = r.get(c, "")
            row[c] = ", ".join(v) if isinstance(v, list) else (v or "")
        out.append(row)
    return out


def _rows(df, list_cols: set[str]) -> list[dict]:
    rows = []
    for r in (df.to_dict("records") if hasattr(df, "to_dict") else df):
        r = {k: ("" if v is None or v != v else str(v).strip()) for k, v in r.items()}
        if not r.get("name"):
            continue
        for c in list_cols:
            r[c] = cvc.split_words(r.get(c))
        rows.append(r)
    return rows


def _lens(conn):
    st.markdown("#### Corporate VC lens")
    st.caption("For a corporate fund: the parent company's businesses (who could pilot a startup), the portfolio and "
               "known co-investors. Profiles get a Corporate fit tab, and AI memos and IC questions use it. "
               "Matching is by keywords in the record, shown with the words that matched.")
    lens = cvc.get_lens(conn)
    if not lens:
        if st.button("Use the Borusan Ventures preset", icon=":material/bolt:"):
            cvc.save_lens(conn, cvc.BORUSAN_PRESET)
            flash("Borusan Ventures lens turned on.")
            st.rerun()
        lens = {"name": "", "parent": "", "units": [], "portfolio": [], "coinvestors": []}
    with st.expander(f"{lens['name'] or 'New lens'}" + (f" · {len(lens['units'])} businesses, "
                     f"{len(lens.get('portfolio', []))} portfolio companies" if lens["units"] else ""),
                     expanded=not lens["units"], icon=":material/domain:"):
        with st.form("cvc_lens", border=False):
            c1, c2 = st.columns(2)
            name = c1.text_input("Fund", lens.get("name", ""), placeholder="e.g. Borusan Ventures")
            parent = c2.text_input("Parent company", lens.get("parent", ""), placeholder="e.g. Borusan Group")
            st.markdown("**Businesses that could pilot a startup** · keywords comma-separated; a keyword matches the "
                        "start of a word, so *manufactur* finds manufacturing")
            units = st.data_editor(_table(lens["units"], ["name", "description", "keywords", "pilot"]),
                                   num_rows="dynamic", width="stretch", key="lens_units")
            st.markdown("**Portfolio**")
            port = st.data_editor(_table(lens.get("portfolio", []), ["name", "year", "theme", "keywords"]),
                                  num_rows="dynamic", width="stretch", key="lens_port")
            st.markdown("**Known co-investors** · aliases are the names to look for in a round's investor list")
            co = st.data_editor(_table(lens.get("coinvestors", []), ["name", "aliases", "companies", "note"]),
                                num_rows="dynamic", width="stretch", key="lens_co")
            if st.form_submit_button("Save lens", type="primary"):
                try:
                    cvc.save_lens(conn, {**lens, "name": name, "parent": parent,
                                         "units": _rows(units, {"keywords"}),
                                         "portfolio": _rows(port, {"keywords"}),
                                         "coinvestors": _rows(co, {"aliases", "companies"})})
                    flash("Corporate VC lens saved.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        if lens["units"] and st.button("Turn the lens off", key="lens_off"):
            cvc.save_lens(conn, None)
            st.rerun()
        if lens.get("as_of"):
            st.caption(f"Preset data: {lens['as_of']}.")

    with st.container(border=True):
        st.markdown("**Example deals** · Flai (portfolio follow-on), Ironloop (new seed) and HAPTOS (pre-seed), each "
                    "with a full profile, a VC case-study memo, deal terms, corporate fit and IC questions.")
        if examples.loaded(conn):
            st.caption(f"Loaded. Find them in the “{examples.COLLECTION}” collection, tagged “example”.")
        elif st.button("Load example deals", icon=":material/description:", key="load_examples"):
            examples.load(conn)
            flash("Flai, Ironloop and HAPTOS added with their memos.")
            st.rerun()
