"""Startup profile – the centre of ScoutAI."""
from __future__ import annotations


import json
from datetime import date

import streamlit as st

from scoutai import automation, brief, pipeline, repo, research, thesis
from scoutai.providers import MODES, estimate_cost, estimate_memo_cost
from scoutai.repo import FIELD_LABELS
from ui.common import PAGES, claim_md, default_provider, due_md, flash, get_conn, hero_profile, source_link, unknown_md
from ui.analysis_tabs import checks_panel, market_tab, traction_tab
from ui.research_controls import proposal_card, run_controls

GROUPS = {
    "Company": ["one_liner", "description", "sector", "geography", "hq_city", "stage", "business_model",
                "founded_year", "website", "linkedin_url"],
    "Product & market": ["product", "target_customers", "why_now"],
    "Traction & funding": ["traction", "customers", "revenue", "employees", "funding_history", "total_raised",
                           "last_round"],
}
LONG_FIELDS = {"description", "product", "target_customers", "why_now", "traction", "funding_history", "notes"}
CLAIM_CHOICES = {"user_note": "Your note / judgement", "sourced_fact": "Sourced fact",
                 "company_reported": "Company-reported"}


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

    founders = repo.list_founders(conn, sid)
    meta = repo.field_meta(conn, sid)
    pending = research.pending_proposals(conn, sid)

    # --- header -------------------------------------------------------------------
    links = []
    if s.get("website"):
        url = s["website"] if "://" in s["website"] else "https://" + s["website"]
        links.append((repo.domain_of(s["website"]), url))
    if s.get("linkedin_url"):
        links.append(("LinkedIn", s["linkedin_url"]))
    links = [(t, u) for t, u in links if u.lower().startswith(("http://", "https://"))]
    st.markdown(hero_profile(s, links), unsafe_allow_html=True)
    v1, v2 = st.columns([4, 1.3], vertical_alignment="center")
    v1.caption(f"Verified by you on {s['last_verified_at']}" if s.get("last_verified_at") else "Not yet verified by you")
    if v2.button("Mark verified today", help="Confirms every filled field is accurate as of today. "
                 "Verified fields are protected from research overwrites.", width="stretch"):
        repo.mark_verified(conn, sid)
        flash("Profile marked verified.")
        st.rerun()

    _action_bar(conn, s)
    _at_a_glance(conn, s, founders, pending)

    # Stable labels + key keep the selected tab across reruns (e.g. after accepting a proposal).
    checks_panel(conn, sid)
    market_kinds = {"competitor", "market_input"}
    default_tab = None
    if pending:
        default_tab = "Market & rivals" if all(p["kind"] in market_kinds for p in pending) else "Research"
    tabs = st.tabs(["Overview", "Team", "Traction", "Market & rivals", "Signals & risks", "Research", "Brief",
                    "Sources & history"], key=f"tabs_{sid}", default=default_tab)
    with tabs[0]:
        _overview(conn, s, meta)
    with tabs[1]:
        _team(conn, s, founders)
    with tabs[2]:
        traction_tab(conn, s)
    with tabs[3]:
        market_tab(conn, s)
    with tabs[4]:
        _signals(conn, s)
    with tabs[5]:
        _research(conn, s, pending)
    with tabs[6]:
        _brief(conn, s)
    with tabs[7]:
        _sources_history(conn, s)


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


def _at_a_glance(conn, s, founders, pending):
    sid = s["id"]
    positives = repo.list_evidence(conn, sid, "positive")
    risks = repo.list_evidence(conn, sid, "risk")
    missing = repo.missing_fields(s, founders)
    fit = thesis.evaluate_fit(s, thesis.active_profile(conn))
    run = research.latest_success(conn, sid)
    fresh = research.freshness(run)

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        st.markdown("**Why it's interesting**")
        if positives:
            for e in positives[:3]:
                st.markdown(f"- {e['text']} {claim_md(e['claim_type'])}")
        else:
            st.markdown(unknown_md("No positive signals recorded"))
    with c2:
        st.markdown("**Risks (negative evidence)**")
        if risks:
            for e in risks[:3]:
                st.markdown(f"- {e['text']} {claim_md(e['claim_type'])}")
        else:
            st.markdown(unknown_md("None recorded – not researched ≠ no risk"))
    with c3:
        st.markdown(f"**Still unknown ({len(missing)})**")
        if missing:
            st.markdown(", ".join(FIELD_LABELS.get(m, m.title()) for m in missing))
        else:
            st.markdown(":green[Key fields complete]")
    with c4:
        st.markdown("**Thesis fit**")
        st.markdown(fit["summary"])
        for c in fit["checks"]:
            icon = {"match": ":green[✓]", "no match": ":red[✗]", "unknown": ":gray[?]"}[c["result"]]
            st.caption(f"{icon} {c['criterion']}: {c['value']}")
        if not fit["checks"]:
            st.page_link(PAGES["settings"], label="Set your criteria", icon=":material/tune:")
    note = fresh["label"]
    if pending:
        note += f" · **{len(pending)} research update{'s' if len(pending) != 1 else ''} waiting for review** (Research tab)"
    st.caption(note)


# --- tabs ----------------------------------------------------------------------------------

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

    for group, fields in GROUPS.items():
        st.markdown(f"#### {group}")
        cols = st.columns(2, gap="large")
        for i, f in enumerate(fields):
            with cols[i % 2]:
                _field_view(s, meta, f)
    st.markdown("#### Notes")
    st.markdown(s.get("notes") or unknown_md("No notes yet"))
    if s.get("tags"):
        st.markdown(" ".join(f":gray-badge[{t.strip()}]" for t in s["tags"].split(",") if t.strip()))


def _team(conn, s, founders):
    sid = s["id"]
    if not founders:
        st.info("No founders recorded. The team is usually the first question in a partner discussion.")
    for f in founders:
        with st.container(border=True):
            a, b = st.columns([5, 1])
            with a:
                link = f" · [profile]({f['profile_url']})" if f.get("profile_url") else ""
                st.markdown(f"**{f['name']}** – {f.get('role') or unknown_md('role unknown')}{link} "
                            f"{claim_md(f.get('claim_type'))} {source_link(f.get('source_url'))}")
                st.markdown(f"Experience: {f.get('experience') or unknown_md()}  \nEducation: {f.get('education') or unknown_md()}")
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


def _signals(conn, s):
    sid = s["id"]
    sections = [("positive", "Positive signals", "Why this could work: team, traction, timing, edge."),
                ("risk", "Risks / negative evidence", "Things that argue against investing – not just missing data."),
                ("question", "Open questions", "What you still need to find out.")]
    cols = st.columns(3, gap="medium")
    for col, (kind, title, help_text) in zip(cols, sections):
        with col:
            st.markdown(f"**{title}**")
            st.caption(help_text)
            items = repo.list_evidence(conn, sid, kind)
            if not items:
                st.markdown(unknown_md("None yet"))
            for e in items:
                a, b = st.columns([6, 1])
                a.markdown(f"{e['text']} {claim_md(e['claim_type'])} {source_link(e['source_url'])}")
                if b.button("✕", key=f"ev_del_{e['id']}", help="Delete"):
                    repo.delete_evidence(conn, e["id"])
                    st.rerun()
    with st.form(f"ev_add_{sid}", clear_on_submit=True):
        st.markdown("**Add a signal, risk or question**")
        c1, c2 = st.columns([1, 3])
        kind = c1.selectbox("Type", ["positive", "risk", "question"],
                            format_func={"positive": "Positive signal", "risk": "Risk", "question": "Open question"}.get)
        text = c2.text_input("Text *")
        c3, c4 = st.columns([1, 3])
        claim = c3.selectbox("Basis", list(CLAIM_CHOICES), format_func=CLAIM_CHOICES.get)
        url = c4.text_input("Source URL (optional)")
        if st.form_submit_button("Add", type="primary"):
            try:
                repo.add_evidence(conn, sid, kind, text, claim, url)
                if url:
                    repo.add_source(conn, sid, url)
                st.rerun()
            except ValueError as e:
                st.error(str(e))


def _research(conn, s, pending):
    sid = s["id"]

    if pending:
        st.markdown(f"#### Review proposed updates ({len(pending)})")
        st.caption("Nothing from research enters the profile until you accept it. Unsourced money, customer and "
                   "credential claims were already removed and kept as unknown.")
        if st.button("Accept all that don't replace existing values", icon=":material/done_all:"):
            accepted, skipped = research.accept_all_safe(conn, sid)
            flash(f"Accepted {accepted}." + (f" {skipped} need individual review." if skipped else ""))
            st.rerun()
        for p in pending:
            proposal_card(conn, p)
        st.divider()

    st.markdown("#### Run research")
    run_controls(conn, s, ["quick", "deep", "market"], key=f"research_{sid}")

    runs = research.runs_for(conn, sid)
    if runs:
        st.markdown("#### History")
    for r in runs:
        label = "AI memo" if r["mode"] == "memo" else MODES.get(r["mode"], {}).get("label", r["mode"])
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
        st.code(saved["content"], language="markdown", wrap_lines=True)
    else:
        with st.container(border=True, key=f"brief_read_{sid}"):
            # Smaller headings on screen; the saved/copied Markdown keeps # and ##.
            st.markdown(saved["content"].replace("\n## ", "\n#### ").replace("# ", "### ", 1))
    c1, c2, _ = st.columns([1, 1.4, 2])
    c1.download_button("Download .md", saved["content"], file_name=f"{s['name']} brief.md", mime="text/markdown",
                       icon=":material/download:")
    with c2.popover("Rebuild", icon=":material/refresh:"):
        st.write("Both options replace the current text, including your edits.")
        if st.button("Quick draft (free)", key=f"regen_{sid}"):
            brief.save_brief(conn, sid, brief.generate_brief(conn, sid), generated=True)
            st.rerun()
        st.divider()
        st.caption(f"AI memo {estimate_memo_cost()}")
        _memo_button(conn, s, replaces=True)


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


def _sources_history(conn, s):
    sid = s["id"]
    c1, c2 = st.columns([1.3, 1], gap="large")
    with c1:
        st.markdown("#### Sources")
        sources = repo.list_sources(conn, sid)
        if not sources:
            st.markdown(unknown_md("No sources saved"))
        for src in sources:
            a, b = st.columns([8, 1])
            a.markdown(f"[{src['title'] or src['url']}]({src['url']})  \n:gray[{src.get('note') or ''} · {src['added_at'][:10]}]")
            if b.button("✕", key=f"src_del_{src['id']}", help="Remove source"):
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
        with st.popover("Delete company", icon=":material/delete:"):
            st.write(f"Permanently delete **{s['name']}** with its founders, signals, research and brief? "
                     "This cannot be undone.")
            if st.button("Delete permanently", type="primary", key=f"del_{sid}"):
                repo.delete_startup(conn, sid)
                flash(f"Deleted {s['name']}.")
                st.switch_page(PAGES["companies"])
