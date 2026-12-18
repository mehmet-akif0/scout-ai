"""Startup profile: a research dashboard first, the full record in tabs below.

Reading order: who they are and the research status → investment snapshot → key metrics → tabs.
Everything shown is the accepted record; new research appears as findings to review until accepted.
"""
from __future__ import annotations

import html
import json
from datetime import date

import streamlit as st

from scoutai import automation, brief, intel, logos, pipeline, repo, research, templates, thesis
from scoutai.providers import MODES, estimate_cost, estimate_memo_cost
from scoutai.repo import FIELD_LABELS
from ui import charts
from ui.analysis_tabs import empty_note, market_tab, risks_tab, traction_tab
from ui.fund_tabs import corporate_fit_tab, ic_section, memo_setup
from ui.common import (PAGES, claim_md, default_provider, due_md, flash, get_conn, hero_profile, source_link,
                       unknown_md)
from ui.research_controls import (REVIEW_TAB, SLOTS_KEY, execute_pending, review_list, run_controls, show_notice,
                                  tab_for)

GROUPS = {
    "Company": ["one_liner", "description", "sector", "geography", "hq_city", "stage", "business_model",
                "founded_year", "website", "linkedin_url"],
    "Product & market": ["product", "target_customers", "why_now"],
    "Traction & funding (as written)": ["traction", "customers", "revenue", "employees", "funding_history",
                                        "total_raised", "last_round"],
}
LONG_FIELDS = {"description", "product", "target_customers", "why_now", "traction", "funding_history", "notes"}
CLAIM_CHOICES = {"user_note": "Your note / judgement", "sourced_fact": "Sourced fact",
                 "company_reported": "Company-reported"}
TABS = ["Overview", "Corporate fit", "Market & Competition", "Traction & Funding", "Team", "Risks & Questions", "Research", "Brief",
        "Sources"]
EV_CLASS = {"sourced_fact": ("ev-sourced", "Sourced fact"), "company_reported": ("ev-company", "Company-reported"),
            "ai_interpretation": ("ev-ai", "AI interpretation"), "user_note": ("ev-user", "Your note")}


def _pick_company(conn):
    st.title("Profile")
    rows = repo.list_startups(conn)
    if not rows:
        st.info("No startups yet.")
        st.page_link(PAGES["companies"], label="Add a startup", icon=":material/add:")
        return
    choice = st.selectbox("Open a company", rows, index=None, format_func=lambda r: r["name"],
                          placeholder="Choose a company…")
    if choice:
        st.query_params["id"] = str(choice["id"])
        st.rerun()


def render():
    conn = get_conn()
    try:
        sid = int(st.query_params.get("id", ""))
    except ValueError:
        sid = None
    s = repo.get_startup(conn, sid) if sid else None
    if not s:
        if sid:
            st.warning("That company no longer exists.")
        _pick_company(conn)
        return

    st.session_state[SLOTS_KEY] = {}  # progress slots registered by this page run
    founders = repo.list_founders(conn, sid)
    meta = repo.field_meta(conn, sid)
    pending = research.pending_proposals(conn, sid)

    _header(conn, s)
    show_notice(sid)
    counts: dict[str, int] = {}
    for p in pending:
        counts[tab_for(p["kind"])] = counts.get(tab_for(p["kind"]), 0) + 1
    _snapshot(conn, s, counts)
    _metric_strip(conn, s, meta)
    _action_bar(conn, s)

    default_tab = max(counts, key=counts.get) if counts else None
    # Fixed labels and key: the selected tab survives reruns (accepting a finding never jumps elsewhere).
    # The default only applies when the profile is first opened.
    tabs = st.tabs(TABS, key=f"tabs_{sid}", default=default_tab)
    with tabs[0]:
        _overview(conn, s, meta)
    with tabs[1]:
        corporate_fit_tab(conn, s)
    with tabs[2]:
        market_tab(conn, s, pending)
    with tabs[3]:
        traction_tab(conn, s, pending)
    with tabs[4]:
        _team(conn, s, founders)
    with tabs[5]:
        risks_tab(conn, s, pending)
    with tabs[6]:
        _research(conn, s, pending, counts)
    with tabs[7]:
        _brief(conn, s)
        st.divider()
        ic_section(conn, s)
    with tabs[8]:
        _sources(conn, s)

    # Last: a requested research runs only after the whole page (the current record) is on screen.
    execute_pending(conn, s)


# --- header, snapshot, metrics ----------------------------------------------------------------

def _header(conn, s):
    sid = s["id"]
    links = []
    if s.get("website"):
        url = s["website"] if "://" in s["website"] else "https://" + s["website"]
        links.append((repo.domain_of(s["website"]), url))
    if s.get("linkedin_url"):
        links.append(("LinkedIn", s["linkedin_url"]))
    links = [(t, u) for t, u in links if u.lower().startswith(("http://", "https://"))]
    if logos.needs_lookup(conn, s):
        with st.spinner("Fetching the logo from the company website…"):
            logo = logos.ensure_logo(conn, s)
    else:
        logo = logos.ensure_logo(conn, s)
    st.markdown(hero_profile(s, links, logo), unsafe_allow_html=True)

    last = research.latest_success(conn, sid)
    market_run = research.latest_success(conn, sid, "market")
    runs = [r for r in research.runs_for(conn, sid) if r["mode"] not in ("memo", "ic")]
    newest = runs[0] if runs else None
    c1, c2, c3 = st.columns([3.4, 1.15, 1.35], vertical_alignment="center", gap="small")
    with c1:
        bits = []
        if last:
            bits.append(f"**{MODES.get(last['mode'], {}).get('label', last['mode'])}** · "
                        f"{research.freshness(last)['label'].replace('Researched ', '')} ({last['finished_at'][:10]})")
        else:
            bits.append("**Not researched yet**")
        if market_run:
            bits.append(f"market scan {research.freshness(market_run)['label'].replace('Researched ', '')}")
        if newest and newest["status"] in ("failed", "interrupted"):
            bits.append(f":red[last run {newest['status']}]")
        elif newest and newest["status"] == "running":
            bits.append(":orange[running now]")
        verified = f"verified by you {s['last_verified_at'][:10]}" if s.get("last_verified_at") else "not verified by you"
        st.markdown(":material/travel_explore: " + " · ".join(bits) + f"  \n:gray[Profile {verified}]")
    with c2:
        if st.button("Mark verified", icon=":material/verified:", width="stretch", type="tertiary",
                     help="Confirms every filled field is accurate as of today. Verified fields are protected "
                          "from research overwrites."):
            repo.mark_verified(conn, sid)
            flash("Profile marked verified.")
            st.rerun()
    with c3:
        with st.popover("Refresh research" if last else "Run research", icon=":material/travel_explore:",
                        type="primary", width="stretch"):
            run_controls(conn, s, ["quick", "deep"], key=f"head_{sid}", compact=True)
    # Progress of a run started from the header shows here, above the dashboard (not inside the popover).
    st.session_state[SLOTS_KEY][f"head_{sid}"] = st.container()


def _ev_chip(claim, verified=False):
    if verified:
        return '<span class="ev ev-verified">Verified</span>'
    cls, label = EV_CLASS.get(claim, (None, None))
    return f'<span class="ev {cls}">{label}</span>' if cls else ""


def _link(url):
    if not url or not str(url).lower().startswith(("http://", "https://")):
        return ""
    return (f'<a class="src" href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">'
            f'{html.escape(repo.domain_of(url) or "source")}</a>')


def _metric_strip(conn, s, meta):
    cards = intel.metric_cards(conn, s, meta)
    out = []
    for c in cards:
        if c["missing"]:
            out.append(f'<div class="kpi missing"><div class="kpi-label">{html.escape(c["label"])}</div>'
                       f'<div class="kpi-value">–</div><div class="kpi-sub">{html.escape(c["sub"])}</div></div>')
            continue
        tip = " · ".join(x for x in [c.get("note"), c.get("quote") and f"“{c['quote']}”"] if x)
        value_cls = "kpi-value long" if c.get("long") else "kpi-value"
        out.append(
            f'<div class="kpi" title="{html.escape(tip, quote=True)}"><div class="kpi-label">{html.escape(c["label"])}</div>'
            f'<div class="{value_cls}">{html.escape(str(c["value"]))}</div>'
            f'<div class="kpi-sub">{html.escape(c["sub"])}</div>'
            f'<div class="kpi-foot">{_ev_chip(c.get("claim"), c.get("verified"))}{_link(c.get("source"))}</div>'
            + (f'<div class="kpi-note">{html.escape(c["note"])}</div>' if c.get("note") else "") + "</div>")
    st.markdown(f'<div class="kpis">{"".join(out)}</div>', unsafe_allow_html=True)


def _evidence_line(e):
    return f"- {e['text']} {claim_md(e['claim_type'])} {source_link(e.get('source_url'))}"


def _snapshot(conn, s, counts):
    snap = intel.snapshot(conn, s)
    with st.container(border=True, key=f"snapshot_{s['id']}"):
        what = snap["what"] or unknown_md("What the company does is not recorded yet")
        who = f" **Sells to:** {snap['who']}" if snap["who"] else " **Sells to:** " + unknown_md("not recorded")
        model = f" · **Model:** {snap['model']}" if snap["model"] else ""
        st.markdown(f"**What they do:** {what}  \n{who.strip()}{model}")
        last = research.latest_success(conn, s["id"])
        if last and last.get("summary"):
            st.caption(f":violet-badge[AI summary] {last['summary']} :gray[— "
                       f"{MODES.get(last['mode'], {}).get('label', '')}, {last['finished_at'][:10]}; "
                       "a synthesis, not a source]")
        c1, c2, c3 = st.columns(3, gap="medium")
        with c1:
            st.markdown("###### Why it matters")
            lines = [_evidence_line(e) for e in snap["why"]]
            if snap["why_now"]:
                lines.append(f"- **Why now:** {snap['why_now']}")
            st.markdown("\n".join(lines) if lines else unknown_md("No positive signals recorded yet"))
        with c2:
            st.markdown("###### Key risks")
            lines = [f"- :red[Conflict:] {f['text']}" for f in snap["conflicts"][:2]]
            lines += [_evidence_line(e) for e in snap["risks"]]
            st.markdown("\n".join(lines) if lines else unknown_md("None recorded – not researched is not no risk"))
            if snap["n_risks"] > 3:
                st.caption(f"{snap['n_risks'] - 3} more in Risks & Questions")
        with c3:
            st.markdown("###### Next questions")
            lines = [f"- {e['text']}" for e in snap["questions"]]
            lines += [f"- :gray[Gap:] {g['text']}" for g in snap["gaps"][: max(0, 3 - len(lines))]]
            st.markdown("\n".join(lines) if lines else unknown_md("No open questions"))
        total = sum(counts.values())
        if total:
            where = ", ".join(f"{n} in {t}" for t, n in counts.items())
            st.caption(f":material/rate_review: **{total} research finding{'s' if total != 1 else ''} waiting for "
                       f"review** ({where}). They are not part of this dashboard until you accept them.")


# --- action bar ------------------------------------------------------------------------

def _on_status_change(conn, sid):
    new = st.session_state[f"status_{sid}"]
    if pipeline.set_status(conn, sid, new):
        flash(f"Moved to {new}.")


def _on_collections_change(conn, sid, by_name, current_ids):
    wanted = {by_name[n] for n in st.session_state[f"colls_{sid}"]}
    for cid in wanted - current_ids:
        repo.add_to_collection(conn, cid, [sid])
    for cid in current_ids - wanted:
        repo.remove_from_collection(conn, cid, [sid])


def _action_bar(conn, s):
    sid = s["id"]
    today = date.today()
    with st.container(border=True):
        c1, c2, c3 = st.columns([0.95, 2.7, 1.35], gap="medium")
        with c1:
            st.selectbox("Pipeline status", pipeline.STATUSES, index=pipeline.STATUSES.index(s["status"])
                         if s["status"] in pipeline.STATUSES else 0, key=f"status_{sid}",
                         on_change=_on_status_change, args=(conn, sid),
                         help="\n".join(f"**{k}** – {v}" for k, v in pipeline.STATUS_HELP.items()))
        with c2:
            with st.form(f"next_{sid}", border=False):
                a, b, c = st.columns([2, 1.45, 0.85], vertical_alignment="bottom")
                action = a.text_input("Next action", value=s.get("next_action") or "",
                                      placeholder="e.g. Ask Deniz for a warm intro")
                due_val = date.fromisoformat(s["next_action_due"]) if s.get("next_action_due") else None
                due = b.date_input("Due", value=due_val, format="YYYY-MM-DD")
                saved = c.form_submit_button("Save")
            if saved:
                try:
                    pipeline.set_next_action(conn, sid, action, due)
                    flash("Next action saved.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
            if s.get("next_action"):
                d1, d2 = st.columns([3, 1], vertical_alignment="center")
                d1.markdown(due_md(s.get("next_action_due"), today.isoformat()) or ":gray[No due date]")
                if d2.button("Done", key=f"done_{sid}", icon=":material/check:"):
                    pipeline.complete_next_action(conn, sid)
                    flash("Next action completed.")
                    st.rerun()
        with c3:
            all_colls = repo.list_collections(conn)
            by_name = {c["name"]: c["id"] for c in all_colls}
            current = repo.collections_for(conn, sid)
            st.multiselect("Collections", list(by_name), default=[c["name"] for c in current], key=f"colls_{sid}",
                           on_change=_on_collections_change, args=(conn, sid, by_name, {c["id"] for c in current}),
                           placeholder="Add to a collection")
            with st.popover("New collection", icon=":material/add:"):
                name = st.text_input("Name", key=f"newcoll_{sid}", placeholder="e.g. Ready for Partner Review")
                if st.button("Create and add", key=f"newcoll_btn_{sid}", type="primary"):
                    try:
                        cid = repo.create_collection(conn, name)
                        repo.add_to_collection(conn, cid, [sid])
                        st.session_state.pop(f"colls_{sid}", None)
                        flash(f"Added to {name}.")
                        st.rerun()
                    except ValueError as e:
                        st.error(str(e))


def _field_view(s, meta, field):
    value = repo.clean(s.get(field))
    m = meta.get(field, {})
    label = FIELD_LABELS.get(field, field)
    if not value:
        st.markdown(f"**{label}**  \n{unknown_md()}")
        return
    badge = claim_md(m.get("claim_type"), bool(m.get("verified")), m.get("origin"))
    src = source_link(m.get("source_url"))
    st.markdown(f"**{label}** {badge} {src}  \n{value}")


def _overview(conn, s, meta):
    sid = s["id"]
    editing = st.toggle("Edit profile", key=f"edit_{sid}")
    if editing:
        with st.form(f"edit_form_{sid}"):
            values = {"name": st.text_input("Company name *", s["name"])}
            for group, fields in GROUPS.items():
                st.markdown(f"##### {group}")
                cols = st.columns(2)
                for i, f in enumerate(fields):
                    target = st if f in LONG_FIELDS else cols[i % 2]
                    widget = target.text_area if f in LONG_FIELDS else target.text_input
                    values[f] = widget(FIELD_LABELS[f], s.get(f) or "", placeholder="Leave empty if unknown")
            st.markdown("##### Notes & tags")
            values["notes"] = st.text_area("Personal notes", s.get("notes") or "", height=140)
            values["tags"] = st.text_input("Tags (comma separated)", s.get("tags") or "")
            st.caption("Your edits are marked as verified by you, so research can't overwrite them silently.")
            if st.form_submit_button("Save changes", type="primary"):
                try:
                    changed = repo.update_startup(conn, sid, values)
                    st.session_state[f"edit_{sid}"] = False
                    flash(f"Saved {len(changed)} change{'s' if len(changed) != 1 else ''}." if changed else "No changes.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        return

    _business_model(s)
    st.markdown("#### Key milestones")
    items = intel.timeline(conn, s, meta)
    if items:
        st.plotly_chart(charts.timeline_chart(items), config=charts.CONFIG, key=f"timeline_{sid}")
        st.caption("Dated events, rounds and founding year from the record. Year-only dates sit mid-year. "
                   "Add milestones in Traction & Funding.")
    else:
        empty_note("No dated milestones yet. Deep research looks for founding date, rounds and launches with "
                   "sources; you can also add them in Traction & Funding.")
    st.markdown("#### Company details")
    for group, fields in GROUPS.items():
        st.markdown(f"##### {group}")
        cols = st.columns(2, gap="large")
        for i, f in enumerate(fields):
            with cols[i % 2]:
                _field_view(s, meta, f)
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("#### Thesis fit")
        fit = thesis.evaluate_fit(s, thesis.active_profile(conn))
        st.markdown(fit["summary"])
        for c in fit["checks"]:
            icon = {"match": ":green[✓]", "no match": ":red[✗]", "unknown": ":gray[?]"}[c["result"]]
            st.caption(f"{icon} {c['criterion']}: {c['value']}")
        if not fit["checks"]:
            st.page_link(PAGES["settings"], label="Set your criteria", icon=":material/tune:")
    with c2:
        st.markdown("#### Notes")
        st.markdown(s.get("notes") or unknown_md("No notes yet"))
        if s.get("tags"):
            st.markdown(" ".join(f":gray-badge[{t.strip()}]" for t in s["tags"].split(",") if t.strip()))


def _business_model(s):
    """Customer → product → revenue, from the record. Shown when at least two of the three are known."""
    parts = [("Customers", s.get("target_customers")), ("Product", s.get("product") or s.get("one_liner")),
             ("How it makes money", s.get("business_model"))]
    known = sum(1 for _, v in parts if repo.clean(v))
    st.markdown("#### Business model")
    if known < 2:
        empty_note("Customers, product and revenue model are not all recorded yet, so no model diagram is drawn.")
        return
    boxes = []
    for label, value in parts:
        text = html.escape(value) if repo.clean(value) else '<span class="muted">Unknown</span>'
        boxes.append(f'<div class="flow-box"><div class="flow-label">{label}</div><div class="flow-text">{text}</div></div>')
    st.markdown('<div class="flow">' + '<div class="flow-arrow">→</div>'.join(boxes) + "</div>", unsafe_allow_html=True)


def _team(conn, s, founders):
    sid = s["id"]
    if not founders:
        empty_note("No founders recorded. The team is usually the first question in a partner discussion; deep "
                   "research looks for founders with sources.", ":material/group:")
    cols = st.columns(2, gap="medium")
    for i, f in enumerate(founders):
        with cols[i % 2], st.container(border=True):
            a, b = st.columns([5, 1.1])
            with a:
                link = f" · [profile]({f['profile_url']})" if (f.get("profile_url") or "").startswith("http") else ""
                st.markdown(f"**{f['name']}** · {f.get('role') or unknown_md('role unknown')}{link}  \n"
                            f"{claim_md(f.get('claim_type'))} {source_link(f.get('source_url'))}")
                st.markdown(f":gray[Experience] {f.get('experience') or unknown_md('not recorded')}  \n"
                            f":gray[Education] {f.get('education') or unknown_md('not recorded')}")
            with b:
                with st.popover("Edit", width="stretch"):
                    with st.form(f"founder_edit_{f['id']}", border=False):
                        name = st.text_input("Name", f["name"])
                        role = st.text_input("Role", f.get("role") or "")
                        exp = st.text_area("Relevant experience", f.get("experience") or "")
                        edu = st.text_input("Education", f.get("education") or "")
                        url = st.text_input("Profile link", f.get("profile_url") or "")
                        if st.form_submit_button("Save", type="primary"):
                            repo.update_founder(conn, f["id"], name=name, role=role, experience=exp, education=edu,
                                                profile_url=url)
                            st.rerun()
                    if st.button("Remove", key=f"fdel_{f['id']}", width="stretch"):
                        repo.delete_founder(conn, f["id"])
                        st.rerun()
    with st.expander("Add founder", icon=":material/person_add:", expanded=not founders):
        with st.form(f"founder_add_{sid}", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Name *")
            role = c2.text_input("Role", placeholder="CEO, CTO…")
            exp = st.text_area("Relevant experience", placeholder="Previous companies, domain expertise")
            c3, c4 = st.columns(2)
            edu = c3.text_input("Education")
            url = c4.text_input("Profile link (LinkedIn etc.)")
            if st.form_submit_button("Add founder", type="primary"):
                try:
                    repo.add_founder(conn, sid, name, role, edu, exp, url)
                    flash(f"Added {name}.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))


def _research(conn, s, pending, counts):
    sid = s["id"]
    review_list(conn, sid, pending, REVIEW_TAB, "Company facts and founders from research. Fields you entered or "
                                                "verified are protected.")
    elsewhere = {t: n for t, n in counts.items() if t != REVIEW_TAB}
    if elsewhere:
        st.caption("Also waiting for review: " + ", ".join(f"{n} in {t}" for t, n in elsewhere.items()) + ".")
    with st.container(border=True):
        st.markdown("#### Run research")
        run_controls(conn, s, ["quick", "deep", "market"], key=f"research_{sid}")

    runs = research.runs_for(conn, sid)
    if runs:
        st.markdown("#### Run history")
    for r in runs:
        label = {"memo": "AI memo", "ic": "IC prep"}.get(r["mode"]) or MODES.get(r["mode"], {}).get("label", r["mode"])
        icon = {"succeeded": "✅", "partial": "🟡", "failed": "❌", "interrupted": "⏸️", "running": "⏳"}.get(r["status"], "•")
        cost = estimate_cost(r["input_tokens"] or 0, r["output_tokens"] or 0, r["web_searches"] or 0)
        with st.expander(f"{icon} {label} · {r['started_at']} · {r['status']}"
                         + (f" · ≈${cost:.2f}" if r["input_tokens"] else "")):
            st.caption(f"Model {r['model'] or '?'} · {research.freshness(r)['label']}"
                       + (f" · {r['web_searches']} searches" if r["web_searches"] is not None else ""))
            if r.get("summary"):
                st.markdown(r["summary"])
            if r.get("error"):
                (st.warning if r["status"] == "partial" else st.error)(r["error"])
            notes = json.loads(r["notes"]) if r.get("notes") else {}
            if notes.get("dropped"):
                st.markdown("**Removed for lack of evidence (kept as unknown):**")
                for d in notes["dropped"]:
                    st.markdown(f"- {d}")
            if notes.get("unknowns"):
                st.markdown("**Reported unknown:** " + ", ".join(notes["unknowns"]))
            if notes.get("retrieved_urls"):
                st.markdown("**Pages consulted:** " + " · ".join(source_link(u) for u in notes["retrieved_urls"][:20]))



def _brief(conn, s):
    sid = s["id"]
    saved = brief.get_brief(conn, sid)
    memo_setup(conn, s)
    if not saved:
        st.write("Prepare an investment brief: what they do, why now, market size, competition, traction, team, "
                 "evidence, risks and next step.")
        c1, c2 = st.columns(2, gap="large")
        with c1, st.container(border=True):
            st.markdown("**Quick draft** :gray-badge[Free]")
            st.caption("Assembled from your record as a structured checklist. No AI call.")
            if st.button("Draft brief", icon=":material/description:", width="stretch"):
                brief.save_brief(conn, sid, brief.generate_brief(conn, sid), generated=True)
                st.rerun()
        with c2, st.container(border=True):
            st.markdown(f"**AI memo** :gray-badge[{estimate_memo_cost()}]")
            st.caption("Written as flowing prose from the facts in this profile only, with source numbers. "
                       "Figures not found in the record are flagged.")
            _memo_button(conn, s, replaces=False)
        return
    stamp = saved["edited_at"] and f"Edited {saved['edited_at']}" or f"Drafted {saved['generated_at']}"
    st.caption(f"{stamp}. Edit freely; regenerate to rebuild from the latest profile.")
    view = st.segmented_control("View", ["Edit", "Preview", "Copy"], default="Preview", key=f"brief_view_{sid}",
                                label_visibility="collapsed")
    if view == "Edit":
        text = st.text_area("Brief (Markdown)", saved["content"], height=480, key=f"brief_text_{sid}")
        if st.button("Save brief", type="primary"):
            brief.save_brief(conn, sid, text)
            flash("Brief saved.")
            st.rerun()
    elif view == "Copy":
        st.caption("Use the copy icon in the top-right of the box.")
        st.code(templates.plain(saved["content"]), language="markdown", wrap_lines=True)
    else:
        with st.container(border=True, key=f"brief_read_{sid}"):
            # Smaller headings on screen; the saved/copied Markdown keeps # and ##.
            st.markdown(saved["content"].replace("\n## ", "\n#### ").replace("# ", "### ", 1))
    c0, c1, c2, _ = st.columns([1, 1, 1.1, 1.4])
    c0.download_button("Download PDF", _brief_pdf(conn, s, saved["content"]), file_name=f"{s['name']} memo.pdf",
                       mime="application/pdf", icon=":material/picture_as_pdf:", type="primary", key=f"brief_pdf_{sid}")
    c1.download_button("Download .md", templates.plain(saved["content"]), file_name=f"{s['name']} brief.md", mime="text/markdown",
                       icon=":material/download:")
    if "Check before sharing" in saved["content"]:
        st.caption(":material/warning: The PDF still includes the “Check before sharing” note. Remove it under Edit "
                   "once you've checked the flagged figures.")
    with c2.popover("Rebuild", icon=":material/refresh:"):
        st.write("Both options replace the current text, including your edits.")
        if st.button("Quick draft (free)", key=f"regen_{sid}"):
            brief.save_brief(conn, sid, brief.generate_brief(conn, sid), generated=True)
            st.rerun()
        st.divider()
        st.caption(f"AI memo {estimate_memo_cost()}")
        _memo_button(conn, s, replaces=True)


def _brief_pdf(conn, s, content: str) -> bytes:
    """The brief as a plain memo-style PDF (cached per content, so reruns don't rebuild it)."""
    from scoutai import cvc
    lens = cvc.get_lens(conn) or {}
    from ui.common import memo_author
    return _pdf_cached(content, s["name"], lens.get("name", ""), memo_author(conn), date.today())


@st.cache_data(show_spinner=False, max_entries=64)
def _pdf_cached(content: str, company: str, fund: str, author: str, on: date) -> bytes:
    from scoutai import memo_pdf
    return memo_pdf.build_pdf(content, company, fund, author, on)


def _memo_button(conn, s, replaces: bool):
    sid = s["id"]
    provider = default_provider()
    blocked, force = None, False
    try:
        automation.check_can_memo(conn, sid, provider)
    except research.ResearchBlocked as b:
        blocked = b
    if blocked and blocked.kind == "credentials":
        st.caption(":material/key: Add ANTHROPIC_API_KEY to .env to use AI memos.")
    elif blocked and blocked.kind == "in_progress":
        st.caption("A memo is being written…")
    elif blocked and blocked.kind == "recent":
        st.caption(blocked.message)
        force = st.checkbox("Write again anyway (new paid request)", key=f"memo_force_{sid}_{replaces}")
    disabled = bool(blocked) and not (blocked.kind == "recent" and force)
    if st.button("Write AI memo", type="primary", icon=":material/auto_awesome:", disabled=disabled,
                 key=f"memo_{sid}_{replaces}", width="stretch"):
        with st.spinner("Writing the memo from your record…"):
            try:
                run_id = automation.generate_memo(conn, sid, provider, force=force)
            except research.ResearchBlocked as b:
                st.error(b.message)
                return
        run = automation.latest_memo_run(conn, sid)
        if run and run["id"] == run_id and run["status"] == "failed":
            st.error(run["error"])
            return
        warnings = json.loads(run["notes"] or "{}").get("warnings") if run else None
        flash("AI memo written." + (" Some items are flagged for checking." if warnings else ""),
              "⚠️" if warnings else "✅")
        st.rerun()


def _sources(conn, s):
    sid = s["id"]
    c1, c2 = st.columns([1.5, 1], gap="large")
    with c1:
        index = intel.source_index(conn, sid)
        st.markdown(f"#### Sources ({len(index)})")
        st.caption("Every page the record cites, with what it supports. Pages only consulted by a run are listed "
                   "in that run's history on the Research tab.")
        if not index:
            st.markdown(unknown_md("No sources saved"))
        for src in index:
            a, b = st.columns([9, 1], vertical_alignment="center")
            title = src.get("title") or repo.domain_of(src["url"]) or src["url"]
            supports = ", ".join(src["supports"][:6]) + (" …" if len(src["supports"]) > 6 else "")
            a.markdown(f"[{title}]({src['url']}) :gray[{repo.domain_of(src['url']) or ''}]  \n"
                       + (f":gray[Supports: {supports}]" if supports else ":gray[Saved, not cited by any finding]"))
            if src.get("id") and b.button("✕", key=f"src_del_{src['id']}", help="Remove source"):
                repo.delete_source(conn, src["id"])
                st.rerun()
        with st.form(f"src_add_{sid}", clear_on_submit=True):
            url = st.text_input("Add source URL")
            title = st.text_input("Title (optional)")
            if st.form_submit_button("Add source"):
                try:
                    repo.add_source(conn, sid, url, title)
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
    with c2:
        st.markdown("#### Pipeline history")
        for e in pipeline.status_history(conn, sid):
            move = e["to_status"] if e["from_status"] in (None, e["to_status"]) else f"{e['from_status']} → {e['to_status']}"
            st.markdown(f":gray[{e['at'][:16]}] {move}" + (f" – {e['note']}" if e.get("note") else ""))
        st.caption(f"Added {s['created_at'][:10]} ({s.get('origin') or 'manual'}) · record ID {s['uid'][:8]}")
        logo = logos.status(conn, sid)
        if logo:
            st.caption(f"Logo from {logo['domain']}: " + ("found" if logo["found"] else f"not found – {logo['note']}")
                       + f" (checked {logo['checked_at'][:16]})")
            if st.button("Look up logo again", icon=":material/refresh:", key=f"logo_retry_{sid}"):
                logos.clear_logo(conn, sid)
                st.rerun()
        with st.popover("Delete company", icon=":material/delete:"):
            st.write(f"Permanently delete **{s['name']}** with its founders, signals, research and brief? "
                     "This cannot be undone.")
            if st.button("Delete permanently", type="primary", key=f"del_{sid}"):
                repo.delete_startup(conn, sid)
                flash(f"Deleted {s['name']}.")
                st.switch_page(PAGES["companies"])
