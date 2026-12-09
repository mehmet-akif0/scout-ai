"""Research controls shared by several profile tabs: review cards, the start button and the runner.

How a run is started, so that browsing never costs money and the current profile stays readable:
1. The Start button's on_click only *records a request* in session state.
2. The profile page renders completely from the record (previous results stay on screen).
3. At the very end of the page, `execute_pending` takes the request out of session state (so a
   rerun cannot start it again) and runs it inside the slot next to the button that asked for it,
   showing the real stages. The database guard in `research.start_research` blocks double starts
   across tabs and sessions as well.
"""
from __future__ import annotations

import time

import streamlit as st

from scoutai import market, research
from scoutai.intel import fmt_value, period_label
from scoutai.providers import MODES, estimate_range, public_demo
from scoutai.repo import FIELD_LABELS
from ui.common import claim_md, default_provider, flash, source_link

REQUEST_KEY = "_research_request"
NOTICE_KEY = "_research_notice"
SLOTS_KEY = "_research_slots"

# Where each kind of finding is reviewed on the profile (each finding appears in exactly one place).
KIND_TAB = {"competitor": "Market & Competition", "market_input": "Market & Competition",
            "metric": "Traction & Funding", "funding_round": "Traction & Funding", "event": "Traction & Funding",
            "risk": "Risks & Questions", "signal": "Risks & Questions", "question": "Risks & Questions"}
REVIEW_TAB = "Research"


def tab_for(kind: str) -> str:
    return KIND_TAB.get(kind, REVIEW_TAB)


def _describe(conn, p) -> str:
    pl = p.get("payload") or {}
    kind = p["kind"]
    if kind == "field":
        label = FIELD_LABELS.get(p["field"], p["field"])
        old = f"~~{p['previous_value']}~~ → " if p.get("previous_value") else ""
        return f"**{label}:** {old}{p['value']}"
    if kind == "founder":
        details = ", ".join(x for x in [pl.get("role"), pl.get("experience"), pl.get("education")] if x)
        return f"**Founder:** {pl.get('name')}" + (f" – {details}" if details else "")
    if kind == "signal":
        return f"**{'Positive signal' if p['field'] == 'positive' else 'Risk'}:** {p['value']}"
    if kind == "risk":
        lines = [f"**Risk:** {p['value']}"]
        if pl.get("basis"):
            lines.append(f":gray[Basis:] {pl['basis']}")
        if pl.get("question"):
            lines.append(f":gray[Ask:] {pl['question']}")
        return "  \n".join(lines)
    if kind == "competitor":
        bits = [pl.get("description"), pl.get("difference") and f"Difference: {pl['difference']}",
                pl.get("target_customers") and f"Sells to: {pl['target_customers']}",
                pl.get("pricing") and f"Price: {pl['pricing']}"]
        site = f" ([site]({pl['website']}))" if pl.get("website") else ""
        return f"**Competitor:** {pl.get('name') or p['value']}{site}" + (
            " – " + " · ".join(b for b in bits if b) if any(bits) else "")
    if kind == "market_input":
        label = market.INPUT_LABELS.get(p["field"], p["field"])
        value = market.fmt_number(market.parse_number(p["value"]))
        if p["field"] == "price" and pl.get("currency"):
            value = market.fmt_money(market.parse_number(p["value"]), pl["currency"]) + " a year"
        current = market.get_inputs(conn, p["startup_id"]).get(p["field"])
        old = f"~~{current['value']}~~ → " if current and current["value"] != p["value"] else ""
        return f"**{label}:** {old}{value}" + (f" – {pl['description']}" if pl.get("description") else "")
    if kind == "metric":
        return (f"**{pl.get('metric')}** · {period_label(pl.get('period'))}: "
                f"**{fmt_value(float(p['value']), pl.get('unit'))}**")
    if kind == "funding_round":
        amount = market.fmt_money(pl["amount"], pl.get("currency")) if pl.get("amount") else "amount undisclosed"
        inv = f" · {', '.join(pl['investors'])}" if pl.get("investors") else ""
        return f"**Funding round:** {pl.get('round')} · {pl.get('date') or 'date unknown'} · {amount}{inv}"
    if kind == "event":
        return f"**Event · {pl.get('date')}:** {p['value']}"
    return f"**Open question:** {p['value']}"


def proposal_card(conn, p):
    conflict = research.conflict_for(conn, p)
    with st.container(border=True):
        st.markdown(_describe(conn, p))
        srcs = " · ".join(source_link(u) for u in p["source_urls"]) or ":gray[no source]"
        st.markdown(f"{claim_md(p['claim_type'])} {srcs}")
        if p.get("evidence_quote"):
            st.caption(f"“{p['evidence_quote']}”")
        override = False
        if conflict == "verified":
            st.warning("This differs from a value you entered or verified. Accepting replaces it.",
                       icon=":material/lock:")
            override = st.checkbox("Replace my value", key=f"ovr_{p['id']}")
        elif conflict == "replace":
            st.caption(":orange[Sources disagree:] accepting replaces the value recorded from another source.")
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


def review_list(conn, sid: int, pending: list[dict], tab: str, intro: str | None = None) -> None:
    """The findings reviewed in this tab, with an accept-all for those that replace nothing."""
    mine = [p for p in pending if tab_for(p["kind"]) == tab]
    if not mine:
        return
    with st.container(border=True, key=f"review_{tab.split()[0].lower()}_{sid}"):
        st.markdown(f"##### {len(mine)} research finding{'s' if len(mine) != 1 else ''} to review")
        st.caption(intro or "Nothing below changes the profile until you accept it. Unsourced figures were "
                            "already removed and kept as unknown.")
        safe = [p for p in mine if not research.conflict_for(conn, p)]
        if len(safe) > 1 and st.button(f"Accept the {len(safe)} that replace nothing", icon=":material/done_all:",
                                       key=f"accept_safe_{tab}_{sid}"):
            for p in safe:
                research.accept_proposal(conn, p["id"])
            flash(f"Accepted {len(safe)}.")
            st.rerun()
        for p in mine:
            proposal_card(conn, p)


# --- starting research ---------------------------------------------------------------------------

def _request(sid: int, mode: str, force: bool, key: str) -> None:
    st.session_state[REQUEST_KEY] = {"sid": sid, "mode": mode, "force": force, "key": key, "at": time.time()}


def run_controls(conn, s, modes: list[str], key: str, slot=None, compact: bool = False):
    """Start button with every guard: key check, already running, recent results reused.
    `slot` is where progress appears; by default right below the button."""
    sid = s["id"]
    provider = default_provider()
    if getattr(provider, "name", "") == "demo":
        if public_demo():
            st.warning("Public demo: this returns sample data, not real research. Turn on live AI research "
                       "in the sidebar to search the web with the Anthropic API.", icon=":material/science:")
        else:
            st.warning("Offline demo provider is on (SCOUTAI_DEMO_PROVIDER=1). Results are fake.")
    if len(modes) > 1:
        mode = st.radio("Depth", modes, horizontal=not compact, key=f"{key}_mode",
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
    running = (st.session_state.get(REQUEST_KEY) or {}).get("sid") == sid
    cost = ("Sample data, no API call and no cost." if getattr(provider, "name", "") == "demo"
            else "Uses Anthropic API credits.")
    st.caption(f"{cost} Research only starts when you press the button; browsing, switching tabs and reloading "
               "never start it.")
    st.button(f"Start {MODES[mode]['label'].lower()}", type="primary", disabled=disabled or running,
              icon=":material/travel_explore:", key=f"{key}_run", on_click=_request, args=(sid, mode, force, key))
    slots = st.session_state.setdefault(SLOTS_KEY, {})
    slots[key] = slot if slot is not None else st.container()


def execute_pending(conn, s) -> None:
    """Run a requested research, once. Call at the end of the page, after everything else rendered."""
    req = st.session_state.get(REQUEST_KEY)
    if not req or req.get("sid") != s["id"]:
        return
    st.session_state.pop(REQUEST_KEY, None)  # taken before running: a rerun can't start it again
    if time.time() - req.get("at", 0) > 120:
        return  # a stale request (e.g. left over from an interrupted page) is dropped, not run
    slot = (st.session_state.get(SLOTS_KEY) or {}).get(req["key"]) or st.container()
    mode, sid = req["mode"], s["id"]
    provider = default_provider()
    label = MODES[mode]["label"]
    with slot:
        with st.status(f"{label} for {s['name']}…", expanded=True) as status:
            try:
                run_id = research.start_research(conn, sid, mode, provider, force=req["force"], progress=st.write)
            except research.ResearchBlocked as b:
                status.update(label="Not started", state="error")
                st.session_state[NOTICE_KEY] = {"sid": sid, "level": "error", "text": b.message}
                st.rerun()
            run = next(r for r in research.runs_for(conn, sid) if r["id"] == run_id)
            if run["status"] == "failed":
                status.update(label="Research failed – your profile is unchanged", state="error")
                st.session_state[NOTICE_KEY] = {
                    "sid": sid, "level": "error",
                    "text": f"{label} failed: {run['error']} Nothing was saved; the profile shows the last "
                            "accepted data."}
                st.rerun()
            n = len(research.pending_proposals(conn, sid))
            status.update(label=f"Done – {n} finding{'s' if n != 1 else ''} to review", state="complete")
    st.session_state[NOTICE_KEY] = {
        "sid": sid, "level": "success",
        "text": f"{label} finished: {n} finding{'s' if n != 1 else ''} waiting for your review."
                + (" Results are partial: the search limit was reached." if run["status"] == "partial" else "")}
    st.rerun()


def show_notice(sid: int) -> None:
    """The outcome of the last run on this profile, until dismissed."""
    notice = st.session_state.get(NOTICE_KEY)
    if not notice or notice.get("sid") != sid:
        return
    box = st.error if notice["level"] == "error" else st.success
    a, b = st.columns([12, 1], vertical_alignment="center")
    with a:
        box(notice["text"], icon=":material/error:" if notice["level"] == "error" else ":material/task_alt:")
    if b.button("✕", key=f"notice_close_{sid}", help="Dismiss"):
        st.session_state.pop(NOTICE_KEY, None)
        st.rerun()
