"""Profile tabs built on structured data: Market & Competition, Traction & Funding, Risks & Questions.

Every chart is drawn from recorded values only. When the data for a chart is missing, a short note
says what is missing and how to get it, instead of an empty or zero-filled chart.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from scoutai import checks, funding, market, repo, traction
from scoutai.intel import fmt_value, period_label
from ui import charts
from ui.common import claim_md, flash, source_link, unknown_md
from ui.research_controls import review_list, run_controls

BASIS = {"company_reported": "Company-reported", "sourced_fact": "Sourced fact (independent)",
         "user_note": "My own estimate / assumption"}
EVIDENCE_SHORT = {"sourced_fact": "Sourced", "company_reported": "Company-reported",
                  "ai_interpretation": "AI – verify", "user_note": "Your note", None: ""}
LEVEL_WORD = {"conflict": ":red-badge[Conflict]", "unverified": ":orange-badge[Unverified]", "gap": ":gray-badge[Gap]"}


def empty_note(text: str, icon: str = ":material/info:") -> None:
    st.caption(f"{icon} {text}")


# --- market & competition -------------------------------------------------------------------

def market_tab(conn, s, pending):
    sid = s["id"]
    review_list(conn, sid, pending, "Market & Competition",
                "Competitors and market numbers from research. Unsourced numbers and prices were removed.")
    _competitors(conn, s)
    st.divider()
    _market_size(conn, sid)
    st.divider()
    with st.container(border=True):
        st.markdown("**Find competitors and market numbers with AI**")
        run_controls(conn, s, ["market"], key=f"market_{sid}")


def _market_size(conn, sid):
    inputs = market.get_inputs(conn, sid)
    size = market.compute(inputs)
    cur = size["currency"]
    st.markdown("#### Market size")
    st.caption("Bottom-up and nested: TAM = potential customers × annual price per customer; SAM and SOM are "
               "your shares of it. ScoutAI only multiplies; it never fills a number in.")
    left, right = st.columns([1.35, 1], gap="large")
    with left:
        if size["tam"] is not None:
            st.plotly_chart(charts.market_chart(size), config=charts.CONFIG, key=f"mkt_chart_{sid}")
            st.caption(" · ".join(f"{k.upper()} {market.fmt_money(size[k], cur)}" for k in ("tam", "sam", "som")
                                  if size[k] is not None) + (f" – {size['customer_label']}" if size["customer_label"] else ""))
            if size["sam"] is None:
                empty_note("Add your serviceable and obtainable shares to see SAM and SOM.")
        else:
            empty_note("No market size yet: it needs a sourced count of potential customers and an annual price. "
                       "Run “Competitors & market” below or enter them under Edit market inputs.")
    with right:
        rows = []
        for key in ("customer_label", "customers", "price", "serviceable_pct", "obtainable_pct"):
            i = inputs.get(key)
            if not i:
                rows.append(f"| {market.INPUT_LABELS[key]} | {unknown_md('missing')} | |")
                continue
            value = i["value"]
            if key == "customers":
                value = market.fmt_number(market.parse_number(value))
            elif key == "price":
                value = market.fmt_money(market.parse_number(value), cur) + " / year"
            elif key in market.PCT_INPUTS:
                value = f"{value}%"
            basis = "Your assumption" if key in market.PCT_INPUTS or i.get("claim_type") == "user_note" else \
                EVIDENCE_SHORT.get(i.get("claim_type"), "")
            rows.append(f"| {market.INPUT_LABELS[key]} | {value} | {basis} {source_link(i.get('source_url'))} |")
        st.markdown("| Input | Value | Basis |\n|---|---|---|\n" + "\n".join(rows))
    _market_form(conn, sid, inputs, size)


def _market_form(conn, sid, inputs, size):
    def val(k, default=""):
        return (inputs.get(k) or {}).get("value") or default

    with st.expander("Edit market inputs", icon=":material/calculate:", expanded=False):
        with st.form(f"market_{sid}"):
            label = st.text_input("Who the customers are", val("customer_label"),
                                  placeholder="e.g. SMEs with 5–50 employees in Turkey")
            c1, c2, c3 = st.columns([1.3, 1.3, 0.8])
            customers = c1.text_input("Potential customers", val("customers"), placeholder="e.g. 120000")
            price = c2.text_input("Annual price per customer", val("price"), placeholder="e.g. 600")
            currencies = list(market.CURRENCIES)
            currency = c3.selectbox("Currency", currencies, index=currencies.index(val("currency", "USD"))
                                    if val("currency", "USD") in currencies else 0)
            c4, c5 = st.columns(2)
            c_basis = c4.selectbox("Basis for customers", list(BASIS), format_func=BASIS.get,
                                   index=list(BASIS).index((inputs.get("customers") or {}).get("claim_type") or "user_note")
                                   if (inputs.get("customers") or {}).get("claim_type") in BASIS else 2)
            c_src = c5.text_input("Source for customers", (inputs.get("customers") or {}).get("source_url") or "")
            c6, c7 = st.columns(2)
            p_basis = c6.selectbox("Basis for price", list(BASIS), format_func=BASIS.get,
                                   index=list(BASIS).index((inputs.get("price") or {}).get("claim_type") or "user_note")
                                   if (inputs.get("price") or {}).get("claim_type") in BASIS else 2)
            p_src = c7.text_input("Source for price", (inputs.get("price") or {}).get("source_url") or "",
                                  placeholder="Pricing page or comparable product")
            c8, c9 = st.columns(2)
            serv = c8.text_input("Serviceable share (%)", val("serviceable_pct"), placeholder="e.g. 40",
                                 help="Your assumption: the share of all potential customers the product can serve today.")
            obt = c9.text_input("Obtainable share (%)", val("obtainable_pct"), placeholder="e.g. 5",
                                help="Your assumption: the share of the serviceable market it can win in 3–5 years.")
            if st.form_submit_button("Save market inputs", type="primary"):
                try:
                    new = {"customer_label": (label, "user_note", None), "customers": (customers, c_basis, c_src),
                           "price": (price, p_basis, p_src), "currency": (currency, "user_note", None),
                           "serviceable_pct": (serv, "user_note", None), "obtainable_pct": (obt, "user_note", None)}
                    changed = 0
                    for key, (value, basis, src) in new.items():
                        old = inputs.get(key) or {}
                        same = (repo.clean(value) == repo.clean(old.get("value"))
                                or (key in market.NUMERIC_INPUTS and value and old.get("value")
                                    and market.parse_number(value) == market.parse_number(old.get("value"))))
                        if same and basis == (old.get("claim_type") or basis) and repo.clean(src) == repo.clean(
                                old.get("source_url")):
                            continue
                        market.set_input(conn, sid, key, value, claim_type=basis, source_url=src, origin="manual")
                        changed += 1
                    flash("Market inputs saved." if changed else "No changes.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))


def _competitors(conn, s):
    sid = s["id"]
    comps = market.list_competitors(conn, sid)
    st.markdown(f"#### Competition ({len(comps)})")
    if not comps:
        empty_note("No competitors recorded yet. “No competition” is rarely true: add the ones you know, or let AI "
                   "find candidates with “Competitors & market” below.")
    else:
        st.caption("Prices appear only when a source states them. :violet[AI – verify] rows were named without a "
                   "page and need checking.")
        rows = [{"Company": f"{s['name']} (this company)", "What they do": s.get("one_liner") or "",
                 "Sells to": s.get("target_customers") or "", "Business model": s.get("business_model") or "",
                 "Price (sourced)": "", "How it differs": "", "Evidence": "", "Source": None}]
        rows += [{"Company": c["name"], "What they do": c.get("description") or "",
                  "Sells to": c.get("target_customers") or "", "Business model": c.get("business_model") or "",
                  "Price (sourced)": c.get("pricing") or "", "How it differs": c.get("difference") or "",
                  "Evidence": EVIDENCE_SHORT.get(c.get("claim_type"), ""),
                  "Source": c.get("source_url") if (c.get("source_url") or "").startswith("http") else None}
                 for c in comps]
        df = pd.DataFrame(rows).replace("", "—")
        st.dataframe(df, hide_index=True, width="stretch", key=f"comp_table_{sid}",
                     column_config={"What they do": st.column_config.TextColumn(width="large"),
                                    "How it differs": st.column_config.TextColumn(width="large"),
                                    "Source": st.column_config.LinkColumn(display_text=r"https?://(?:www\.)?([^/]+)")})
        with st.expander("Edit or remove competitors", icon=":material/edit:"):
            for c in comps:
                a, b = st.columns([5, 1.2], vertical_alignment="center")
                site = f" · [site]({c['website']})" if (c.get("website") or "").startswith(("http://", "https://")) else ""
                a.markdown(f"**{c['name']}**{site} {claim_md(c.get('claim_type'))} {source_link(c.get('source_url'))}")
                with b.popover("Edit", width="stretch"):
                    with st.form(f"comp_edit_{c['id']}", border=False):
                        name = st.text_input("Name", c["name"])
                        web = st.text_input("Website", c.get("website") or "")
                        desc = st.text_area("What they do", c.get("description") or "")
                        who = st.text_input("Sells to", c.get("target_customers") or "")
                        model = st.text_input("Business model", c.get("business_model") or "")
                        price = st.text_input("Price (with where it's stated)", c.get("pricing") or "")
                        diff = st.text_area("How this company differs", c.get("difference") or "")
                        if st.form_submit_button("Save", type="primary"):
                            try:
                                market.update_competitor(conn, c["id"], name=name, website=web, description=desc,
                                                         difference=diff, target_customers=who, business_model=model,
                                                         pricing=price)
                                st.rerun()
                            except ValueError as e:
                                st.error(str(e))
                    if st.button("Remove competitor", key=f"comp_del_{c['id']}"):
                        market.delete_competitor(conn, c["id"])
                        st.rerun()

    with st.expander("Add a competitor", icon=":material/add:", expanded=False):
        with st.form(f"comp_add_{sid}", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Name *")
            web = c2.text_input("Website", placeholder="https://…")
            desc = st.text_input("What they do")
            c3, c4, c5 = st.columns(3)
            who = c3.text_input("Sells to")
            model = c4.text_input("Business model")
            price = c5.text_input("Price (only if stated somewhere)")
            diff = st.text_input("How this company differs")
            if st.form_submit_button("Add competitor", type="primary"):
                try:
                    market.add_competitor(conn, sid, name, web, desc, diff, claim_type="user_note",
                                          source_url=web if web.startswith(("http://", "https://")) else None,
                                          target_customers=who, business_model=model, pricing=price)
                    flash(f"Added {name}.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))


# --- traction & funding ---------------------------------------------------------------------

def traction_tab(conn, s, pending):
    sid = s["id"]
    review_list(conn, sid, pending, "Traction & Funding",
                "Figures, rounds and milestones from research. Each needs a retrieved source; estimates were "
                "removed and kept as unknown.")
    st.markdown("#### Traction")
    _metrics(conn, s)
    st.divider()
    st.markdown("#### Funding")
    _rounds(conn, s)
    st.divider()
    st.markdown("#### Milestones")
    _events(conn, s)


def _metrics(conn, s):
    sid = s["id"]
    sums = traction.summaries(conn, sid)
    if not sums:
        empty_note("No traction figures yet. Deep research looks for sourced revenue, ARR, customer and user numbers; "
                   "you can also add figures from the deck or data room below. Nothing here is estimated.",
                   ":material/monitoring:")
    for name, sm in sums.items():
        last = sm["latest"]
        with st.container(border=True):
            a, b = st.columns([1, 2.4], gap="large")
            with a:
                delta = None
                if sm["pop"] is not None:
                    delta = f"{traction.fmt_pct(sm['pop'])} vs previous {sm['period_word']}"
                st.metric(name, fmt_value(last["value"], last.get("unit")), delta=delta,
                          help=f"Latest: {period_label(last['period'])}")
                lines = []
                if sm["per_period"] is not None and sm["points"] >= 2:
                    lines.append(f"{traction.fmt_pct(sm['per_period'])} a {sm['period_word']} on average over "
                                 f"{sm['months']} {sm['period_word']}s (computed)")
                if sm["yoy"] is not None:
                    lines.append(f"{traction.fmt_pct(sm['yoy'])} year on year (computed)")
                if sm["gaps"]:
                    lines.append(f"{sm['gaps']} {sm['period_word']}{'s' if sm['gaps'] != 1 else ''} missing in between "
                                 "(left empty, not filled in)")
                if sm["excluded"]:
                    lines.append(f"{len(sm['excluded'])} entr{'ies' if len(sm['excluded']) != 1 else 'y'} with another "
                                 "period length or unit not compared")
                for line in lines:
                    st.caption(line)
                st.markdown(" ".join(claim_md(c) for c in sorted({p["claim_type"] or "" for p in sm["series"]}) if c)
                            + " " + " ".join(dict.fromkeys(source_link(p.get("source_url"))
                                                          for p in sm["series"] if p.get("source_url"))))
            with b:
                if sm["points"] >= 2:
                    st.plotly_chart(charts.traction_chart(name, sm), config=charts.CONFIG,
                                    key=f"trac_{sid}_{name}")
                else:
                    empty_note(f"One data point ({period_label(last['period'])}). A trend needs at least two "
                               f"comparable {sm['period_word']}ly figures; none is drawn from a single point.")
            pts = traction.list_metrics(conn, sid, name)
            with st.expander(f"Data points ({len(pts)})"):
                for p in sorted(pts, key=lambda p: traction._sort_key(p["period"]), reverse=True):
                    c1, c2, c3 = st.columns([1.2, 3, 0.5], vertical_alignment="center")
                    c1.markdown(f"**{period_label(p['period'])}**")
                    quote = f"  \n:gray[“{p['evidence_quote']}”]" if p.get("evidence_quote") else ""
                    c2.markdown(f"{fmt_value(p['value'], p.get('unit'))} {claim_md(p['claim_type'])} "
                                f"{source_link(p.get('source_url'))}{quote}")
                    if c3.button("✕", key=f"mdel_{p['id']}", help="Delete this data point"):
                        traction.delete_metric(conn, p["id"])
                        st.rerun()

    with st.expander("Add a data point", icon=":material/add_chart:", expanded=False):
        options = list(dict.fromkeys(list(sums) + traction.COMMON_METRICS + ["ARR", "Revenue (annual)"])) + ["Other…"]
        with st.form(f"metric_add_{sid}", clear_on_submit=True):
            c1, c2, c3 = st.columns([1.6, 1, 1])
            metric = c1.selectbox("Metric", options)
            other = c1.text_input("Name, if Other", placeholder="e.g. Weekly orders")
            period = c2.text_input("Period", value=date.today().strftime("%Y-%m"),
                                   help="A month (2026-03), a quarter (2026-Q1) or a full year (2025).")
            value = c3.number_input("Value", min_value=0.0, step=1.0, format="%.2f")
            c4, c5, c6 = st.columns([1, 1.6, 2])
            unit = c4.text_input("Unit", placeholder="USD, TRY, users…")
            basis = c5.selectbox("Basis", [k for k in BASIS if k != "user_note"], format_func=BASIS.get)
            url = c6.text_input("Source (deck, data room or link)", placeholder="https://…")
            st.caption("Re-entering the same metric and period replaces that entry.")
            if st.form_submit_button("Add data point", type="primary"):
                name = other.strip() if metric == "Other…" else metric
                try:
                    traction.add_metric(conn, sid, name, period, value, unit, basis, url)
                    flash(f"Added {name} for {traction.normalize_any_period(period)[0]}.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))


def _rounds(conn, s):
    sid = s["id"]
    rounds = funding.list_rounds(conn, sid)
    if not rounds:
        empty_note("No funding rounds recorded. Deep research lists rounds a source reports; undisclosed amounts "
                   "stay undisclosed.", ":material/payments:")
    else:
        totals = funding.disclosed_totals(rounds)
        undisclosed = [r for r in rounds if r.get("amount") is None]
        charted = [cur for cur in totals if sum(1 for r in rounds if r.get("currency") == cur) >= 2]
        if charted:
            cols = st.columns(len(charted))
            for col, cur in zip(cols, charted):
                with col:
                    st.plotly_chart(charts.rounds_chart(rounds, cur), config=charts.CONFIG,
                                    key=f"rounds_{sid}_{cur}")
        df = pd.DataFrame([{
            "Round": r["round"], "Date": r.get("announced") or "unknown",
            "Amount": market.fmt_money(r["amount"], r["currency"]) if r.get("amount") is not None else "Undisclosed",
            "Investors": r.get("investors") or "—", "Evidence": EVIDENCE_SHORT.get(r.get("claim_type"), ""),
            "Source": r.get("source_url") if (r.get("source_url") or "").startswith("http") else None,
        } for r in rounds])
        st.dataframe(df, hide_index=True, width="stretch", key=f"rounds_table_{sid}",
                     column_config={"Source": st.column_config.LinkColumn(
                         display_text=r"https?://(?:www\.)?([^/]+)")})
        notes = []
        if totals:
            notes.append("Disclosed total: " + ", ".join(market.fmt_money(v, k) for k, v in totals.items())
                         + (" (currencies are not converted or added together)" if len(totals) > 1 else ""))
        if undisclosed:
            notes.append(f"{len(undisclosed)} round{'s' if len(undisclosed) != 1 else ''} with undisclosed amount, "
                         "not counted and not drawn as zero")
        for n in notes:
            st.caption(n)
        with st.expander("Remove a round"):
            for r in rounds:
                a, b = st.columns([6, 1], vertical_alignment="center")
                a.markdown(f"{r['round']} · {r.get('announced') or 'date unknown'} {claim_md(r.get('claim_type'))}")
                if b.button("✕", key=f"rdel_{r['id']}", help="Remove this round"):
                    funding.delete_round(conn, r["id"])
                    st.rerun()
    with st.expander("Add a round", icon=":material/add:"):
        with st.form(f"round_add_{sid}", clear_on_submit=True):
            c1, c2, c3, c4 = st.columns([1.2, 1, 1, 0.8])
            name = c1.text_input("Round *", placeholder="Seed, Series A…")
            when = c2.text_input("Date", placeholder="2025-03 or 2025")
            amount = c3.text_input("Amount", placeholder="Empty if undisclosed")
            cur = c4.selectbox("Currency", list(market.CURRENCIES))
            c5, c6, c7 = st.columns([2, 1.3, 2])
            investors = c5.text_input("Investors")
            basis = c6.selectbox("Basis", list(BASIS), format_func=BASIS.get)
            url = c7.text_input("Source", placeholder="https://…")
            if st.form_submit_button("Add round", type="primary"):
                try:
                    funding.add_round(conn, sid, name, when, market.parse_number(amount) if amount.strip() else None,
                                      cur if amount.strip() else None, investors, basis, url)
                    if url.startswith(("http://", "https://")):
                        repo.add_source(conn, sid, url)
                    flash(f"Added {name}.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))


def _events(conn, s):
    sid = s["id"]
    events = funding.list_events(conn, sid)
    if not events:
        empty_note("No dated milestones yet (launches, partnerships, key hires). They appear on the Overview timeline.")
    for e in events:
        a, b = st.columns([8, 1], vertical_alignment="center")
        a.markdown(f"**{e['happened']}** · {e['title']} :gray[({funding.EVENT_KINDS.get(e.get('kind'), 'Other')})] "
                   f"{claim_md(e.get('claim_type'))} {source_link(e.get('source_url'))}")
        if b.button("✕", key=f"edel_{e['id']}", help="Remove this milestone"):
            funding.delete_event(conn, e["id"])
            st.rerun()
    with st.expander("Add a milestone", icon=":material/add:"):
        with st.form(f"event_add_{sid}", clear_on_submit=True):
            c1, c2, c3 = st.columns([1, 2.4, 1.2])
            when = c1.text_input("Date *", placeholder="2025-09")
            title = c2.text_input("What happened *")
            kind = c3.selectbox("Kind", [k for k in funding.EVENT_KINDS if k != "funding"],
                                format_func=funding.EVENT_KINDS.get)
            c4, c5 = st.columns([1.3, 3])
            basis = c4.selectbox("Basis", list(BASIS), format_func=BASIS.get)
            url = c5.text_input("Source", placeholder="https://…")
            if st.form_submit_button("Add milestone", type="primary"):
                try:
                    funding.add_event(conn, sid, when, title, kind, basis, url)
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))


# --- risks & questions ------------------------------------------------------------------------

RISK_CLAIMS = {"user_note": "Your judgement", "sourced_fact": "Sourced fact", "company_reported": "Company-reported"}


def risks_tab(conn, s, pending):
    sid = s["id"]
    review_list(conn, sid, pending, "Risks & Questions",
                "Risks, signals and questions from research. A risk without a source is marked as AI interpretation.")
    found = checks.run_checks(conn, sid)
    st.markdown("#### Risks")
    risks = repo.list_evidence(conn, sid, "risk")
    if not risks:
        empty_note("No risks recorded. Not researched is not the same as no risk.")
    else:
        df = pd.DataFrame([{
            "Risk": r["text"], "What it rests on": r.get("basis") or "—",
            "Ask to verify": r.get("follow_up") or "—",
            "Evidence": EVIDENCE_SHORT.get(r.get("claim_type"), ""),
            "Source": r.get("source_url") if (r.get("source_url") or "").startswith("http") else None,
        } for r in risks])
        st.dataframe(df, hide_index=True, width="stretch", key=f"risk_table_{sid}",
                     column_config={"Risk": st.column_config.TextColumn(width="medium"),
                                    "What it rests on": st.column_config.TextColumn(width="medium"),
                                    "Ask to verify": st.column_config.TextColumn(width="medium"),
                                    "Source": st.column_config.LinkColumn(display_text=r"https?://(?:www\.)?([^/]+)")})

    if found:
        st.markdown("#### Consistency checks")
        st.caption("Where claims and evidence disagree (conflicts), rest on thin ground, or are missing.")
        for f in found:
            st.markdown(f"{LEVEL_WORD[f['level']]} {f['text']}")

    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("#### Positive signals")
        _evidence_list(conn, sid, "positive", "None recorded yet.")
    with c2:
        st.markdown("#### Open questions")
        _evidence_list(conn, sid, "question", "None yet. Add what you still need to find out.")
    if risks:
        with st.expander("Remove a risk"):
            _evidence_list(conn, sid, "risk", "", compact=True)

    with st.form(f"ev_add_{sid}", clear_on_submit=True):
        st.markdown("**Add a risk, signal or question**")
        c1, c2 = st.columns([1, 3])
        kind = c1.selectbox("Type", ["risk", "positive", "question"],
                            format_func={"positive": "Positive signal", "risk": "Risk", "question": "Open question"}.get)
        text = c2.text_input("Text *")
        c3, c4 = st.columns(2)
        basis = c3.text_input("What it rests on (risks)")
        follow = c4.text_input("Question to verify it (risks)")
        c5, c6 = st.columns([1, 3])
        claim = c5.selectbox("Basis", list(RISK_CLAIMS), format_func=RISK_CLAIMS.get)
        url = c6.text_input("Source URL (optional)")
        if st.form_submit_button("Add", type="primary"):
            try:
                repo.add_evidence(conn, sid, kind, text, claim, url, basis=basis if kind == "risk" else None,
                                  follow_up=follow if kind == "risk" else None)
                if url:
                    repo.add_source(conn, sid, url)
                st.rerun()
            except ValueError as e:
                st.error(str(e))


def _evidence_list(conn, sid, kind, empty, compact=False):
    items = repo.list_evidence(conn, sid, kind)
    if not items and empty:
        st.markdown(unknown_md(empty))
    for e in items:
        a, b = st.columns([8, 1], vertical_alignment="center")
        a.markdown(f"{e['text']} {claim_md(e['claim_type'])} {source_link(e['source_url'])}")
        if b.button("✕", key=f"ev_del_{kind}_{e['id']}{'_c' if compact else ''}", help="Delete"):
            repo.delete_evidence(conn, e["id"])
            st.rerun()
