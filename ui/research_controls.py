"""Research controls shared by several profile tabs: review cards and the start button."""
from __future__ import annotations

import streamlit as st

from scoutai import market, research
from scoutai.providers import MODES, estimate_range, public_demo
from scoutai.repo import FIELD_LABELS
from ui.common import claim_md, default_provider, flash, source_link


def proposal_card(conn, p):
    conflict = research.conflict_for(conn, p)
    with st.container(border=True):
        if p["kind"] == "field":
            label = FIELD_LABELS.get(p["field"], p["field"])
            old = f"~~{p['previous_value']}~~ → " if p.get("previous_value") else ""
            st.markdown(f"**{label}:** {old}{p['value']}")
        elif p["kind"] == "founder":
            pl = p["payload"] or {}
            details = ", ".join(x for x in [pl.get("role"), pl.get("experience"), pl.get("education")] if x)
            st.markdown(f"**Founder:** {pl.get('name')}" + (f" – {details}" if details else ""))
        elif p["kind"] == "signal":
            st.markdown(f"**{'Positive signal' if p['field'] == 'positive' else 'Risk'}:** {p['value']}")
        elif p["kind"] == "competitor":
            pl = p["payload"] or {}
            bits = " ".join(x for x in [pl.get("description"), pl.get("difference") and f"Difference: {pl['difference']}"]
                            if x)
            site = f" ([site]({pl['website']}))" if pl.get("website") else ""
            st.markdown(f"**Competitor:** {pl.get('name') or p['value']}{site}" + (f" – {bits}" if bits else ""))
        elif p["kind"] == "market_input":
            pl = p["payload"] or {}
            label = market.INPUT_LABELS.get(p["field"], p["field"])
            value = market.fmt_number(market.parse_number(p["value"]))
            if p["field"] == "price" and pl.get("currency"):
                value = market.fmt_money(market.parse_number(p["value"]), pl["currency"]) + " a year"
            current = market.get_inputs(conn, p["startup_id"]).get(p["field"])
            old = f"~~{current['value']}~~ → " if current and current["value"] != p["value"] else ""
            st.markdown(f"**{label}:** {old}{value}" + (f" – {pl['description']}" if pl.get("description") else ""))
        else:
            st.markdown(f"**Open question:** {p['value']}")
        srcs = " · ".join(source_link(u) for u in p["source_urls"]) or ":gray[no source]"
        st.markdown(f"{claim_md(p['claim_type'])} {srcs}")
        if p.get("evidence_quote"):
            st.caption(f"“{p['evidence_quote']}”")
        override = False
        if conflict == "verified":
            st.warning("You verified the current value. Accepting replaces it.", icon=":material/lock:")
            override = st.checkbox("Replace my verified value", key=f"ovr_{p['id']}")
        elif conflict == "replace":
            st.caption("Accepting replaces the current (unverified) value.")
        a, b, _ = st.columns([1, 1, 3])
        if a.button("Accept", key=f"acc_{p['id']}", type="primary", disabled=conflict == "verified" and not override):
            try:
                research.accept_proposal(conn, p["id"], override_verified=override)
                st.rerun()
            except (research.VerifiedConflict, ValueError) as e:
                st.error(str(e))
        if b.button("Reject", key=f"rej_{p['id']}"):
            research.reject_proposal(conn, p["id"])
            st.rerun()


def run_controls(conn, s, modes: list[str], key: str):
    """Start button with every guard: key check, already running, recent results reused."""
    sid = s["id"]
    provider = default_provider()
    if getattr(provider, "name", "") == "demo":
        if public_demo():
            st.warning("Public demo: this returns sample data, not real research. Turn on live AI research "
                       "in the sidebar to search the web with the Anthropic API.", icon=":material/science:")
        else:
            st.warning("Offline demo provider is on (SCOUTAI_DEMO_PROVIDER=1). Results are fake.")
    if len(modes) > 1:
        mode = st.radio("Depth", modes, horizontal=True, key=f"{key}_mode",
                        format_func=lambda m: MODES[m]["label"],
                        captions=[f"{MODES[m]['description']} {estimate_range(m)}" for m in modes])
    else:
        mode = modes[0]
        st.caption(f"{MODES[mode]['description']} {estimate_range(mode)}")
    force = False
    blocked = None
    try:
        research.check_can_start(conn, sid, mode, provider, force=False)
    except research.ResearchBlocked as b:
        blocked = b
    if blocked and blocked.kind == "credentials":
        st.info(blocked.message, icon=":material/key:")
    elif blocked and blocked.kind == "in_progress":
        st.info("Research for this company is running in another tab or session. Refresh in a minute.",
                icon=":material/hourglass_top:")
    elif blocked and blocked.kind == "recent":
        st.info(blocked.message, icon=":material/history:")
        force = st.checkbox("Run again anyway (new paid request)", key=f"{key}_force_{mode}")
    disabled = bool(blocked) and not (blocked.kind == "recent" and force)
    st.caption("Uses your Anthropic API credits. Research only starts when you press the button.")
    if st.button(f"Start {MODES[mode]['label'].lower()}", type="primary", disabled=disabled,
                 icon=":material/travel_explore:", key=f"{key}_run"):
        with st.status(f"{MODES[mode]['label']} for {s['name']}…", expanded=True) as status:
            st.write("Searching the web and reading sources. Keep this tab open.")
            try:
                run_id = research.start_research(conn, sid, mode, provider, force=force)
            except research.ResearchBlocked as b:
                status.update(label="Not started", state="error")
                st.error(b.message)
                return
            run = next(r for r in research.runs_for(conn, sid) if r["id"] == run_id)
            if run["status"] == "failed":
                status.update(label="Research failed – nothing was saved", state="error")
                st.error(run["error"])
                return
            n = len(research.pending_proposals(conn, sid))
            status.update(label=f"Done – {n} update{'s' if n != 1 else ''} to review", state="complete")
        flash(f"Research finished: {n} proposed update{'s' if n != 1 else ''} to review."
              + (" Results are partial." if run["status"] == "partial" else ""))
        st.rerun()
