"""Batch research control, used on the Companies list and on Collections."""
from __future__ import annotations

import streamlit as st

from scoutai import automation
from scoutai.providers import MODES, estimate_bounds
from ui.common import default_provider, flash


def batch_research(conn, startup_ids: list[int], key: str):
    provider = default_provider()
    ok, reason = provider.available()
    if not ok:
        st.info(reason, icon=":material/key:")
        return
    mode = st.radio("Depth", ["quick", "deep", "market"], horizontal=True, key=f"{key}_mode",
                    format_func=lambda m: MODES[m]["label"])
    force = st.checkbox("Include companies researched in the last 14 days", key=f"{key}_force")
    plan = automation.plan_batch(conn, startup_ids, mode, provider, force)
    runnable = [p for p in plan if p["run"]]
    skipped = [p for p in plan if not p["run"]]
    if skipped:
        st.caption("Skipping: " + ", ".join(f"{p['name']} ({p['reason']})" for p in skipped[:8])
                   + (" …" if len(skipped) > 8 else ""))
    if not runnable:
        st.caption("Nothing to research with these settings.")
        return
    limit = st.number_input("Maximum companies this time", min_value=1, max_value=len(runnable),
                            value=min(len(runnable), 10), key=f"{key}_limit")
    low, high = estimate_bounds(mode)
    st.caption(f"Runs one after another. Estimated total ≈ ${low * limit:.2f}–${high * limit:.2f}. "
               "Results arrive as proposals to review on each profile.")
    if st.button(f"Research {limit} compan{'y' if limit == 1 else 'ies'}", type="primary", key=f"{key}_go",
                 icon=":material/travel_explore:"):
        bar = st.progress(0.0, text="Starting…")

        def progress(i, n, name, status):
            bar.progress(i / n, text=f"{i}/{n} · {name}: {status}")

        summary = automation.run_batch(conn, startup_ids, mode, provider, force=force, limit=limit,
                                       on_progress=progress)
        msg = (f"Batch research: {summary['succeeded'] + summary['partial']} done, {summary['failed']} failed, "
               f"{summary['proposals']} updates to review.")
        if summary["stopped"]:
            st.error(summary["stopped"])
            msg += " Stopped early."
        flash(msg, "🔎")
        if not summary["stopped"]:
            st.rerun()
