"""Fund-facing views on a profile: corporate fit, memo setup (house style + deal terms) and IC prep."""
from __future__ import annotations

import streamlit as st

from scoutai import automation, cvc, research, returns, templates
from scoutai.providers import estimate_memo_cost
from ui.common import PAGES, default_provider, flash, memo_author, set_memo_author

RESULT_BADGE = {"signal": ":green-badge[Signal]", "no signal": ":gray-badge[No signal]",
                "unknown": ":orange-badge[Not enough data]"}


# --- corporate fit tab ------------------------------------------------------------------------

def corporate_fit_tab(conn, s):
    fit = cvc.evaluate(conn, s["id"])
    if not fit:
        st.write("Set up a corporate VC lens to see which parent-company business could pilot this startup, "
                 "which portfolio companies it sits next to, and which of its investors the fund already knows.")
        if st.button("Use the Borusan Ventures preset", icon=":material/bolt:", key=f"lens_preset_{s['id']}"):
            cvc.save_lens(conn, cvc.BORUSAN_PRESET)
            flash("Borusan Ventures lens turned on. Edit it in Settings.")
            st.rerun()
        st.page_link(PAGES["settings"], label="Or build your own lens in Settings", icon=":material/tune:")
        return

    st.markdown(f"#### {fit['fund']} lens")
    st.caption(f"{fit['summary']}. Matched on words in this record (no AI, no score); "
               "a thin record shows as not enough data, never as a poor fit.")
    signal = [u for u in fit["units"] if u["result"] == "signal"]
    left, right = st.columns([1.35, 1], gap="large")
    with left:
        st.markdown(f"**Which {fit['parent'] or 'group'} business could pilot it?**")
        for u in fit["units"]:
            with st.container(border=True):
                st.markdown(f"**{u['name']}** {RESULT_BADGE[u['result']]}  \n:gray[{u['description']}]")
                if u["hits"]:
                    st.caption("Matched: " + ", ".join(u["hits"]))
                    st.markdown(f":material/science: *Pilot idea:* {u['pilot']}")
    with right:
        with st.container(border=True):
            st.markdown("**Closest portfolio companies**")
            if fit["neighbours"]:
                for n in fit["neighbours"]:
                    st.markdown(f"- **{n['name']}** · {n['theme']} ({n['year']})  \n  :gray[shared: "
                                f"{', '.join(n['shared'])}]")
            else:
                st.caption("No overlap with the portfolio: a new theme for the fund.")
        with st.container(border=True):
            st.markdown("**Investors the fund already knows**")
            if fit["coinvestors"]:
                for c in fit["coinvestors"]:
                    note = f" · {c['note']}" if c["note"] else ""
                    st.markdown(f"- **{c['name']}**: co-invested in {', '.join(c['companies'])}{note}")
                st.caption("A warm path to the lead and to shared diligence.")
            elif fit["has_investor_data"]:
                st.caption("None of the recorded investors has co-invested with the fund: a new relationship.")
            else:
                st.caption("No investors recorded. Add rounds in Traction & Funding, or run deep research.")
        if signal:
            with st.container(border=True):
                st.markdown("**Suggested first pilot**")
                st.write(f"{signal[0]['name']}: {signal[0]['pilot']}.")
    st.caption("This lens feeds the AI memo's Strategic fit section and the IC questions.")


# --- memo setup: house style and deal terms ----------------------------------------------------

def memo_setup(conn, s):
    sid = s["id"]
    choice = templates.get_choice(conn)
    with st.expander(f"Memo setup · format: {templates.TEMPLATES[choice]['label']}", icon=":material/tune:"):
        keys = list(templates.TEMPLATES)
        picked = st.radio("Memo format", keys, index=keys.index(choice), horizontal=True,
                          format_func=lambda k: templates.TEMPLATES[k]["label"], key=f"tpl_{sid}")
        st.caption(templates.TEMPLATES[picked]["description"])
        if picked != choice:
            templates.set_choice(conn, picked)
            st.rerun()
        if picked == "custom":
            sample = st.text_area("Paste your fund's sample memo", templates.get_custom(conn), height=220,
                                  key=f"tpl_custom_{sid}",
                                  placeholder="Paste a memo you like. Its facts are ignored; only its structure is used.")
            learned = templates.learned_sections(sample)
            if learned:
                st.caption(f"Sections found ({len(learned)}): " + " · ".join(learned))
            if st.button("Save sample", key=f"tpl_save_{sid}"):
                try:
                    templates.set_custom(conn, sample)
                    flash("Sample saved. AI memos now follow its structure.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
            if not templates.get_custom(conn):
                st.caption(":material/info: Until a sample is saved, the standard format is used.")
        author = st.text_input("Your name for the PDF's From line", memo_author(conn), key=f"tpl_author_{sid}",
                               placeholder="e.g. Mehmet Akif Alpay", max_chars=80)
        if author.strip() != memo_author(conn):
            set_memo_author(conn, author)
        st.divider()
        _deal_terms(conn, sid)


def _deal_terms(conn, sid):
    st.markdown("**Deal terms (your assumptions)**")
    st.caption("Used for the recommendation and exit analysis. ScoutAI does the arithmetic; the AI only quotes it, "
               "marked (est.).")
    t = returns.get_terms(conn, sid)
    with st.form(f"deal_{sid}", border=False):
        c1, c2, c3 = st.columns(3)
        vals = {
            "check": c1.number_input(returns.FIELDS["check"], min_value=0.0, value=t["check"], step=50_000.0,
                                     format="%.0f"),
            "post_money": c2.number_input(returns.FIELDS["post_money"], min_value=0.0, value=t["post_money"],
                                          step=1_000_000.0, format="%.0f"),
            "round_size": c3.number_input(returns.FIELDS["round_size"], min_value=0.0, value=t["round_size"],
                                          step=500_000.0, format="%.0f"),
            "dilution_pct": c1.number_input(returns.FIELDS["dilution_pct"], min_value=0.0, max_value=95.0,
                                            value=t["dilution_pct"], step=5.0),
            "years": c2.number_input(returns.FIELDS["years"], min_value=1.0, max_value=15.0, value=t["years"],
                                     step=1.0),
        }
        d1, d2, d3 = st.columns(3)
        vals["exit_low"] = d1.number_input(returns.FIELDS["exit_low"], min_value=0.0, value=t["exit_low"],
                                           step=10_000_000.0, format="%.0f")
        vals["exit_base"] = d2.number_input(returns.FIELDS["exit_base"], min_value=0.0, value=t["exit_base"],
                                            step=10_000_000.0, format="%.0f")
        vals["exit_high"] = d3.number_input(returns.FIELDS["exit_high"], min_value=0.0, value=t["exit_high"],
                                            step=10_000_000.0, format="%.0f")
        if st.form_submit_button("Save deal terms"):
            try:
                returns.save_terms(conn, sid, vals)
                flash("Deal terms saved.")
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    r = returns.compute(t)
    if r["entry_ownership"] is None:
        st.caption(":material/info: Enter our check and the post-money valuation to see ownership and returns.")
        return
    m1, m2, m3 = st.columns(3)
    m1.metric("Ownership at entry", returns.pct(r["entry_ownership"], 2))
    m2.metric("Ownership at exit", returns.pct(r["exit_ownership"], 2),
              help="After the dilution you entered")
    m3.metric("Exit needed for 10x", returns.money(r["exit_for_10x"]))
    if r["scenarios"]:
        st.dataframe([{"Case": sc["label"], "Exit": returns.money(sc["exit"]), "Proceeds": returns.money(sc["proceeds"]),
                       "MOIC": f"{sc['moic']:.1f}x", "IRR": returns.pct(sc["irr"], 0)} for sc in r["scenarios"]],
                     hide_index=True, width="stretch")


# --- IC prep ----------------------------------------------------------------------------------

def ic_section(conn, s):
    sid = s["id"]
    st.markdown("#### IC prep")
    st.caption("The five hardest questions a partner would ask about this deal, answered from the record. "
               "Where the record can't answer, it says what to find out.")
    run = automation.latest_ic(conn, sid)
    if run and run["status"] == "succeeded" and run["questions"]:
        cols = st.columns(2, gap="medium")
        for i, item in enumerate(run["questions"]):
            with cols[i % 2], st.container(border=True):
                st.markdown(f"**{item['q']}**")
                answer = item["a"] or "–"
                st.markdown(f":orange[{answer}]" if answer.lower().startswith("not in the record") else answer)
        st.caption(f"Written {run['finished_at']}.")
    elif run and run["status"] == "failed":
        st.error(run["error"] or "The questions could not be written.")
    provider = default_provider()
    ok, reason = provider.available()
    if not ok:
        st.caption(":material/key: Add ANTHROPIC_API_KEY to .env to use IC prep.")
        return
    label = "Rewrite IC questions" if run else "Prepare IC questions"
    if st.button(f"{label} ({estimate_memo_cost()})", icon=":material/gavel:", key=f"ic_{sid}"):
        with st.spinner("Thinking like a partner…"):
            try:
                automation.generate_ic(conn, sid, provider)
            except research.ResearchBlocked as b:
                st.error(b.message)
                return
        st.rerun()
