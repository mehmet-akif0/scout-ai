"""Profile tabs for traction, market sizing and competitors, plus the consistency-check panel."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from scoutai import checks, market, research, traction
from ui.common import claim_md, flash, source_link, unknown_md
from ui.research_controls import proposal_card, run_controls

BASIS = {"company_reported": "Company-reported", "sourced_fact": "Sourced fact (independent)",
         "user_note": "My own estimate / assumption"}
LEVEL_ICON = {"conflict": ":material/error:", "unverified": ":material/help:", "gap": ":material/radio_button_unchecked:"}
LEVEL_WORD = {"conflict": ":red-badge[Conflict]", "unverified": ":orange-badge[Unverified]", "gap": ":gray-badge[Gap]"}


# --- consistency checks -------------------------------------------------------------------

def checks_panel(conn, sid: int):
    found = checks.run_checks(conn, sid)
    if not found:
        return
    counts = {lvl: sum(f["level"] == lvl for f in found) for lvl in ("conflict", "unverified", "gap")}
    parts = [f"{n} {lvl if n == 1 else lvl + 's'}".replace("unverifieds", "unverified")
             for lvl, n in counts.items() if n]
    with st.expander("Consistency checks: " + ", ".join(parts), icon=":material/fact_check:",
                     expanded=bool(counts["conflict"])):
        st.caption("Where the company's claims and the evidence disagree, or rest on thin ground. "
                   "Conflicts also appear in the brief and AI memo.")
        for f in found:
            st.markdown(f"{LEVEL_WORD[f['level']]} {f['text']}")


# --- traction ---------------------------------------------------------------------------------

def _this_month() -> str:
    return date.today().strftime("%Y-%m")


def traction_tab(conn, s):
    sid = s["id"]
    sums = traction.summaries(conn, sid)
    if not sums:
        st.info("No traction data yet. Add monthly figures from the deck, data room or founder update; "
                "ScoutAI computes growth from them. Nothing here is estimated.", icon=":material/monitoring:")
    for name, sm in sums.items():
        pts = traction.list_metrics(conn, sid, name)
        last = sm["latest"]
        unit = last.get("unit") or ""
        with st.container(border=True):
            a, b = st.columns([1, 2.4], gap="large")
            with a:
                st.metric(name, f"{market.fmt_number(last['value'])} {unit}".strip(),
                          delta=traction.fmt_pct(sm["mom"]) + " MoM" if sm["mom"] is not None else None,
                          help=f"Latest entry: {last['period']}")
                lines = []
                if sm["cmgr"] is not None and sm["months"] >= 2:
                    lines.append(f"{traction.fmt_pct(sm['cmgr'])} a month on average over {sm['months']} months")
                if sm["yoy"] is not None:
                    lines.append(f"{traction.fmt_pct(sm['yoy'])} year on year")
                if sm["gaps"]:
                    lines.append(f"{sm['gaps']} month{'s' if sm['gaps'] != 1 else ''} missing in between")
                for line in lines:
                    st.caption(line)
                claims = {p["claim_type"] for p in pts}
                st.markdown(" ".join(claim_md(c) for c in sorted(claims)))
            with b:
                if len(pts) >= 2:
                    df = pd.DataFrame({"Month": [p["period"] for p in pts], name: [p["value"] for p in pts]})
                    st.line_chart(df, x="Month", y=name, height=190, color="#0F5A44")
                else:
                    st.caption("Add a second month to see the trend.")
            with st.expander(f"Data points ({len(pts)})"):
                for p in reversed(pts):
                    c1, c2, c3 = st.columns([1.2, 3, 0.5], vertical_alignment="center")
                    c1.markdown(f"**{p['period']}**")
                    c2.markdown(f"{p['value']:,.2f}".rstrip("0").rstrip(".") + (f" {p['unit']}" if p.get("unit") else "")
                                + f" {claim_md(p['claim_type'])} {source_link(p.get('source_url'))}")
                    if c3.button("✕", key=f"mdel_{p['id']}", help="Delete this data point"):
                        traction.delete_metric(conn, p["id"])
                        st.rerun()

    with st.expander("Add a data point", icon=":material/add_chart:", expanded=not sums):
        options = list(dict.fromkeys(list(sums) + traction.COMMON_METRICS)) + ["Other…"]
        with st.form(f"metric_add_{sid}", clear_on_submit=True):
            c1, c2, c3 = st.columns([1.6, 1, 1])
            metric = c1.selectbox("Metric", options)
            other = c1.text_input("Name, if Other", placeholder="e.g. Weekly orders")
            period = c2.text_input("Month", value=_this_month(), help="Format: YYYY-MM")
            value = c3.number_input("Value", min_value=0.0, step=1.0, format="%.2f")
            c4, c5, c6 = st.columns([1, 1.6, 2])
            unit = c4.text_input("Unit", placeholder="USD, TRY, users…")
            basis = c5.selectbox("Basis", [k for k in BASIS if k != "user_note"], format_func=BASIS.get)
            url = c6.text_input("Source (deck, data room or link)", placeholder="https://…")
            st.caption("Re-entering the same metric and month replaces that entry.")
            if st.form_submit_button("Add data point", type="primary"):
                name = other.strip() if metric == "Other…" else metric
                try:
                    traction.add_metric(conn, sid, name, period, value, unit, basis, url)
                    flash(f"Added {name} for {traction.normalize_period(period)}.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))


# --- market & rivals ------------------------------------------------------------------------

def _pending_market(conn, sid):
    return [p for p in research.pending_proposals(conn, sid) if p["kind"] in ("competitor", "market_input")]


def market_tab(conn, s):
    sid = s["id"]
    pending = _pending_market(conn, sid)
    if pending:
        st.markdown(f"#### AI findings to review ({len(pending)})")
        st.caption("Nothing below changes the record until you accept it. Unsourced market numbers were removed.")
        for p in pending:
            proposal_card(conn, p)
        st.divider()

    _market_size(conn, sid)
    st.divider()
    _competitors(conn, s)
    st.divider()
    with st.container(border=True):
        st.markdown("**Find competitors and market numbers with AI**")
        run_controls(conn, s, ["market"], key=f"market_{sid}")


def _market_size(conn, sid):
    inputs = market.get_inputs(conn, sid)
    size = market.compute(inputs)
    cur = size["currency"]
    st.markdown("#### Market size")
    st.caption("Bottom-up: potential customers × what one customer pays per year = TAM. Your serviceable and "
               "obtainable shares give SAM and SOM. ScoutAI only multiplies; it never fills a number in for you.")
    m1, m2, m3 = st.columns(3)
    m1.metric("TAM", market.fmt_money(size["tam"], cur) if size["tam"] is not None else "–",
              help="Total addressable market: every potential customer, buying at the annual price.")
    m2.metric("SAM", market.fmt_money(size["sam"], cur) if size["sam"] is not None else "–",
              help="Serviceable market: the share the company can actually reach with its product and geography.")
    m3.metric("SOM", market.fmt_money(size["som"], cur) if size["som"] is not None else "–",
              help="Obtainable market: the share it can realistically win in the next few years.")
    if size["missing"]:
        st.caption("Still needed: " + ", ".join(m.lower() for m in size["missing"]) + ".")

    for key in ("customers", "price"):
        i = inputs.get(key)
        if i:
            origin = " · from AI research, accepted by you" if i.get("origin") == "research" else ""
            st.caption(f"{market.INPUT_LABELS[key]}: {claim_md(i.get('claim_type'))} "
                       f"{source_link(i.get('source_url'))}{origin}")

    def val(k, default=""):
        return (inputs.get(k) or {}).get("value") or default

    with st.expander("Edit market inputs", icon=":material/calculate:", expanded=size["tam"] is None):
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
                        same = (repo_clean(value) == repo_clean(old.get("value"))
                                or (key in market.NUMERIC_INPUTS and value and old.get("value")
                                    and market.parse_number(value) == market.parse_number(old.get("value"))))
                        if same and basis == (old.get("claim_type") or basis) and repo_clean(src) == repo_clean(
                                old.get("source_url")):
                            continue
                        market.set_input(conn, sid, key, value, claim_type=basis, source_url=src, origin="manual")
                        changed += 1
                    flash("Market inputs saved." if changed else "No changes.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))


def repo_clean(v):
    v = (str(v).strip() if v is not None else "")
    return v or None


def _competitors(conn, s):
    sid = s["id"]
    comps = market.list_competitors(conn, sid)
    st.markdown(f"#### Competitors ({len(comps)})")
    if not comps:
        st.markdown(unknown_md("None recorded yet. Add the ones you know, or let AI find candidates below."))
    else:
        rows = [{"Company": s["name"] + " (this company)", "What they do": s.get("one_liner") or "",
                 "How it differs": "", "Basis": ""}]
        rows += [{"Company": c["name"], "What they do": c.get("description") or "",
                  "How it differs": c.get("difference") or "",
                  "Basis": {"sourced_fact": "Sourced", "company_reported": "Company site",
                            "ai_interpretation": "AI – verify", "user_note": "Your note"}.get(c.get("claim_type"), "")}
                 for c in comps]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                     column_config={"What they do": st.column_config.TextColumn(width="large"),
                                    "How it differs": st.column_config.TextColumn(width="large")})
        for c in comps:
            a, b = st.columns([5, 1.2], vertical_alignment="center")
            site = f" · [site]({c['website']})" if (c.get("website") or "").startswith(("http://", "https://")) else ""
            a.markdown(f"**{c['name']}**{site} {claim_md(c.get('claim_type'))} {source_link(c.get('source_url'))}")
            with b.popover("Edit", width="stretch"):
                with st.form(f"comp_edit_{c['id']}", border=False):
                    name = st.text_input("Name", c["name"])
                    web = st.text_input("Website", c.get("website") or "")
                    desc = st.text_area("What they do", c.get("description") or "")
                    diff = st.text_area("How this company differs", c.get("difference") or "")
                    if st.form_submit_button("Save", type="primary"):
                        try:
                            market.update_competitor(conn, c["id"], name=name, website=web, description=desc,
                                                     difference=diff)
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
            diff = st.text_input("How this company differs")
            if st.form_submit_button("Add competitor", type="primary"):
                try:
                    market.add_competitor(conn, sid, name, web, desc, diff, claim_type="user_note",
                                          source_url=web if web.startswith(("http://", "https://")) else None)
                    flash(f"Added {name}.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
