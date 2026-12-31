"""Shared UI helpers: database connection, navigation, small display components."""
from __future__ import annotations

import hmac
import html
import os
import time
from pathlib import Path

import streamlit as st

from scoutai import db, funding, market, pipeline, providers, repo, research, traction
from scoutai.providers import public_demo
from scoutai.research import CLAIM_LABELS

PAGES: dict[str, st.Page] = {}  # filled by app.py


def load_dotenv(path: Path) -> None:
    """Minimal .env reader (no dependency). Existing environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _secret(name: str) -> str:
    """Environment first (.env, shell, Streamlit Cloud root-level secrets), then st.secrets."""
    value = os.environ.get(name)
    if value:
        return value
    try:
        return str(st.secrets.get(name, "") or "")
    except Exception:  # no secrets file
        return ""


MAX_CODE_ATTEMPTS = 5


def session_api_key() -> str | None:
    """The key live research may use in this browser session.

    Locally (not a public demo) this is None and the provider reads ANTHROPIC_API_KEY as before.
    In a public demo the server's key is only handed out after the access code was entered in this
    session; otherwise a visitor can bring their own key, held in session memory only."""
    if not public_demo():
        return None
    if st.session_state.get("ai_unlocked") and _secret("SCOUTAI_ACCESS_CODE"):
        return _secret("ANTHROPIC_API_KEY") or None
    return st.session_state.get("ai_own_key") or None


def default_provider():
    return providers.default_provider(api_key=session_api_key())


def ai_access_sidebar() -> None:
    """Public demo only: lets the owner (access code) or a visitor (own key) turn on live AI research."""
    owner_ready = bool(_secret("SCOUTAI_ACCESS_CODE") and _secret("ANTHROPIC_API_KEY"))
    with st.sidebar:
        if session_api_key():
            who = "the owner's key" if st.session_state.get("ai_unlocked") else "your own key"
            st.success(f"Live AI research is on for this browser session ({who}). Research and memos make "
                       "real, paid Anthropic API calls.", icon=":material/bolt:")
            if st.button("Turn off live AI", key="ai_lock", icon=":material/lock:", width="stretch"):
                st.session_state.pop("ai_unlocked", None)
                st.session_state.pop("ai_own_key", None)
                st.rerun()
        else:
            st.info("Shared demo workspace: other visitors see your changes, and data resets when the app "
                    "restarts. AI features return sample data until you turn on live AI research below.",
                    icon=":material/science:")
            with st.expander("Turn on live AI research", icon=":material/key:"):
                if owner_ready:
                    attempts = st.session_state.get("ai_code_attempts", 0)
                    with st.form("ai_unlock", border=False):
                        code = st.text_input("Access code", type="password", key="ai_code",
                                             disabled=attempts >= MAX_CODE_ATTEMPTS)
                        if st.form_submit_button("Unlock", disabled=attempts >= MAX_CODE_ATTEMPTS):
                            if hmac.compare_digest(code.encode(), _secret("SCOUTAI_ACCESS_CODE").encode()):
                                st.session_state.ai_unlocked = True
                                st.session_state.pop("ai_code_attempts", None)
                                st.rerun()
                            st.session_state.ai_code_attempts = attempts + 1
                            time.sleep(1.5)
                            st.error("Wrong access code.")
                    if attempts >= MAX_CODE_ATTEMPTS:
                        st.caption("Too many attempts. Reload the page to try again.")
                    st.caption("Or use your own key:")
                with st.form("ai_own_key_form", border=False):
                    key = st.text_input("Your Anthropic API key", type="password", placeholder="sk-ant-…",
                                        key="ai_key_input")
                    if st.form_submit_button("Use my key"):
                        key = key.strip()
                        if key.startswith("sk-ant-") and len(key) > 20:
                            st.session_state.ai_own_key = key
                            st.rerun()
                        st.error("That doesn't look like an Anthropic API key (it starts with sk-ant-).")
                st.caption("The key stays in this browser session's memory only: it is never saved to the "
                           "database or shown to other visitors, and it is forgotten when you close the tab.")


@st.cache_resource
def _prepare_database(path: str) -> str:
    conn = db.connect(path)
    research.mark_stale_runs(conn)
    if public_demo() and not conn.execute("SELECT 1 FROM startups LIMIT 1").fetchone():
        seed_public_demo(conn)
    conn.close()
    return path


def get_conn():
    path = _prepare_database(str(db.DEFAULT_DB_PATH))
    if "conn" not in st.session_state:
        st.session_state.conn = db.connect(path)
    return st.session_state.conn


def go_profile(startup_id: int):
    st.switch_page(PAGES["profile"], query_params={"id": str(startup_id)})


def profile_link(s: dict, label: str | None = None):
    st.page_link(PAGES["profile"], label=label or s["name"], query_params={"id": str(s["id"])})


def flash(message: str, icon: str = "✅"):
    """Show a toast after the next rerun (st.rerun would otherwise swallow it)."""
    st.session_state.setdefault("_flash", []).append((message, icon))


def show_flash():
    for message, icon in st.session_state.pop("_flash", []):
        st.toast(message, icon=icon)


def status_badge(status: str | None):
    status = status or "Discovered"
    st.badge(status, color=pipeline.STATUS_COLOR.get(status, "gray"))


def status_md(status: str | None) -> str:
    status = status or "Discovered"
    return f":{pipeline.STATUS_COLOR.get(status, 'gray')}-badge[{status}]"


def claim_md(claim_type: str | None, verified: bool = False, origin: str | None = None) -> str:
    if verified:
        return ":green-badge[✓ Verified]"
    if claim_type == "sourced_fact":
        return ":blue-badge[Sourced fact]"
    if claim_type == "company_reported":
        return ":orange-badge[Company-reported]"
    if claim_type == "ai_interpretation":
        return ":violet-badge[AI interpretation]"
    if origin == "import":
        return ":gray-badge[Imported · unverified]"
    if claim_type == "user_note":
        return ":gray-badge[Your note]"
    return ""


def source_link(url: str | None) -> str:
    """A Markdown link showing the source's domain. Only http(s) links are linked."""
    if not url:
        return ""
    if not str(url).lower().startswith(("http://", "https://")):
        return f":gray[{url}]"
    return f"[{repo.domain_of(url) or 'source'}]({url})"


def unknown_md(text: str = "Unknown") -> str:
    return f":gray[_{text}_]"


def facts_line(s: dict) -> str:
    parts = [s.get("sector"), s.get("geography"), s.get("stage"), s.get("business_model")]
    return ", ".join(p for p in parts if p) or "Sector, geography and stage unknown"


def facts_chips(s: dict, extra: list[str] | None = None) -> str:
    """Known facts as quiet chips; unknown ones are simply left out."""
    parts = [s.get("sector"), s.get("geography"), s.get("stage"), s.get("business_model")]
    chips = [f":gray-badge[{p}]" for p in parts if p]
    if not chips:
        chips = [unknown_md("Sector, geography and stage unknown")]
    return " ".join(chips + (extra or []))


def due_md(due: str | None, today: str) -> str:
    if not due:
        return ""
    if due < today:
        return f":red-badge[Overdue since {due}]"
    if due == today:
        return ":orange-badge[Due today]"
    return f":gray[Due {due}]"


FORWARD = ["Discovered", "Researching", "Shortlisted", "Contacted", "Pitched"]

# Deep tones for company tiles, picked per company so each keeps its own colour.
TONES = ["#4f46e5", "#0891b2", "#7c3aed", "#059669", "#d97706", "#db2777", "#2563eb", "#dc2626"]
STATUS_HEX = {"gray": "#71717a", "blue": "#60a5fa", "violet": "#a78bfa", "orange": "#fbbf24", "green": "#34d399",
              "red": "#f87171"}


def _esc(text) -> str:
    return html.escape(str(text), quote=True)


def tone_for(s: dict) -> str:
    key = (s.get("uid") or s.get("name") or "").encode("utf-8")
    return TONES[sum(key) % len(TONES)]


def initials(name: str) -> str:
    words = [w for w in (name or "?").replace("(sample)", "").split() if w[:1].isalnum()]
    return "".join(w[0] for w in words[:2]).upper() or "?"


def status_pill(status: str | None) -> str:
    status = status or "Discovered"
    color = STATUS_HEX[pipeline.STATUS_COLOR.get(status, "gray")]
    return f'<span class="pill" style="--c:{color}">{_esc(status)}</span>'


def stage_track_counts(counts: dict[str, int]) -> str:
    """Today: the pipeline as one track; each stage links to the filtered company list."""
    segs = []
    for s in FORWARD:
        n = counts.get(s, 0)
        segs.append(f'<a class="seg{"" if n else " empty"}" href="companies?status={_esc(s)}" target="_self">'
                    f'<span class="n">{n}</span><span class="l">{_esc(s)}</span></a>')
    off = [f'<a class="off" href="companies?status={_esc(s)}" target="_self">{_esc(s)} <b>{counts.get(s, 0)}</b></a>'
           for s in ("Passed", "Tracking") if counts.get(s)]
    side = f'<div class="track-off">{"".join(off)}</div>' if off else ""
    return f'<div class="track-wrap"><nav class="track" aria-label="Pipeline">{"".join(segs)}</nav>{side}</div>'


def stage_track_position(status: str | None) -> str:
    """Profile: where this company sits on the track."""
    status = status or "Discovered"
    parked = status not in FORWARD
    idx = FORWARD.index(status) if not parked else -1
    segs = []
    for i, s in enumerate(FORWARD):
        state = "future" if parked or i > idx else ("now" if i == idx else "done")
        cur = ' aria-current="step"' if state == "now" else ""
        segs.append(f'<div class="seg {state}"{cur}><span class="l">{_esc(s)}</span></div>')
    note = f'<div class="track-off"><span class="parked {_esc(status.lower())}">{_esc(status)}</span></div>' if parked else ""
    return f'<div class="track-wrap mini{" parked" if parked else ""}"><div class="track">{"".join(segs)}</div>{note}</div>'


def hero_today(greeting: str, date_text: str, summary: str, counts: dict[str, int]) -> str:
    return (f'<section class="hero"><div class="hero-top"><div><h1 class="hero-title">{_esc(greeting)}</h1>'
            f'<p class="hero-sub">{_esc(summary)}</p></div><p class="hero-date">{_esc(date_text)}</p></div>'
            f'{stage_track_counts(counts)}</section>')


def _logo_img(logo: str | None, name: str, cls: str) -> str:
    """The stored logo as an <img>, or '' (callers then show the initials)."""
    if not logo or not logo.startswith("data:image/") or '"' in logo:
        return ""
    return f'<img class="{cls}" src="{logo}" alt="{_esc(name)} logo">'


def hero_profile(s: dict, links: list[tuple[str, str]], logo: str | None = None) -> str:
    place = ", ".join(dict.fromkeys(p for p in (s.get("hq_city"), s.get("geography")) if p))
    founded = f"Founded {s['founded_year']}" if s.get("founded_year") else None
    facts = [s.get("sector"), place, s.get("stage"), s.get("business_model"), founded]
    chips = "".join(f'<span class="chip">{_esc(f)}</span>' for f in facts if f)
    chips += "".join(f'<a class="chip link" href="{_esc(u)}" target="_blank" rel="noopener">{_esc(t)}</a>'
                     for t, u in links)
    one = (f'<p class="hero-sub">{_esc(s["one_liner"])}</p>' if s.get("one_liner")
           else '<p class="hero-sub muted">No one-liner yet. What does the company do?</p>')
    img = _logo_img(logo, s["name"], "mono-img")
    mark = (f'<div class="mono logo">{img}</div>' if img
            else f'<div class="mono" style="--t:{tone_for(s)}">{_esc(initials(s["name"]))}</div>')
    return (f'<section class="hero profile"><div class="hero-id">{mark}'
            f'<div class="hero-text"><h1 class="hero-title">{_esc(s["name"])}</h1>{one}'
            f'<div class="chips">{chips}</div></div></div>'
            f'{stage_track_position(s.get("status"))}</section>')


def company_cards(rows: list[dict], research_info: dict | None = None, logos: dict | None = None) -> str:
    """A gallery of companies: a coloured tile per company, then name, one-liner, status and research state."""
    cards = []
    research_info = research_info or {}
    logos = logos or {}
    for s in rows:
        img = _logo_img(logos.get(s["id"]), s["name"], "card-logo-img")
        mark = (f'<span class="card-logo">{img}</span>' if img
                else f'<span class="card-initials">{_esc(initials(s["name"]))}</span>')
        info = research_info.get(s["id"]) or {}
        meta = [f'Researched {_esc(info["last"][:10])}' if info.get("last") else "Not researched"]
        if info.get("pending"):
            meta.append(f'<b>{int(info["pending"])} to review</b>')
        meta_html = f'<div class="card-meta">{" · ".join(meta)}</div>'
        sector = _esc(s.get("sector") or "Sector unknown")
        line = _esc(s.get("one_liner") or "No one-liner yet")
        cards.append(
            f'<a class="card" href="profile?id={int(s["id"])}" target="_self">'
            f'<div class="card-art" style="--t:{tone_for(s)}">{mark}'
            f'<span class="card-sector">{sector}</span></div>'
            f'<div class="card-body"><h3>{_esc(s["name"])}</h3><p>{line}</p>{status_pill(s.get("status"))}{meta_html}'
            '</div></a>')
    return f'<div class="cards">{"".join(cards)}</div>'


SAMPLE_STARTUPS = [
    {"name": "Lumen Ledger (sample)", "website": "https://example.com/lumen", "one_liner":
     "Bookkeeping autopilot for Turkish SMEs (fictional sample).", "sector": "Fintech", "geography": "Turkey",
     "stage": "Seed", "business_model": "B2B SaaS", "tags": "sample, diaspora"},
    {"name": "Pixel Bazaar (sample)", "website": "https://example.com/pixel", "one_liner":
     "Casual puzzle games with live-ops tooling (fictional sample).", "sector": "Mobile Gaming",
     "geography": "Turkey", "stage": "Pre-seed", "tags": "sample, gaming"},
    {"name": "Harbor Health (sample)", "website": "https://example.com/harbor", "one_liner":
     "Remote triage for clinics (fictional sample).", "sector": "Healthtech", "geography": "Germany",
     "tags": "sample"},
]


def load_samples(conn) -> None:
    for s in SAMPLE_STARTUPS:
        repo.create_startup(conn, s, origin="import")
    pid = repo.list_startups(conn, search="Lumen Ledger")[0]["id"]
    pipeline.set_status(conn, pid, "Researching")
    repo.add_founder(conn, pid, "Sample Founder", "CEO")




def seed_public_demo(conn) -> None:
    """Fictional companies with market, competitor and traction data, so visitors see every feature."""
    from datetime import date, timedelta

    load_samples(conn)
    extra = [
        {"name": "Ferry Freight (sample)", "sector": "Logistics", "geography": "Turkey", "stage": "Seed",
         "one_liner": "Digital freight booking for small exporters (fictional sample).", "tags": "sample"},
        {"name": "Atlas Robotics (sample)", "sector": "Robotics", "geography": "Germany", "stage": "Series A",
         "one_liner": "Picking robots for mid-size warehouses (fictional sample).", "tags": "sample"},
        {"name": "Kite Learn (sample)", "sector": "Edtech", "geography": "Turkey", "stage": "Pre-seed",
         "one_liner": "Exam-prep tutoring over WhatsApp (fictional sample).", "tags": "sample"},
    ]
    ids = {s["name"]: repo.create_startup(conn, s, origin="import") for s in extra}
    pipeline.set_status(conn, ids["Ferry Freight (sample)"], "Pitched")
    pipeline.set_status(conn, ids["Atlas Robotics (sample)"], "Shortlisted")
    pipeline.set_status(conn, ids["Kite Learn (sample)"], "Contacted")
    lumen = repo.list_startups(conn, search="Lumen Ledger")[0]["id"]
    today = date.today()
    pipeline.set_next_action(conn, lumen, "Call the founder about the pilot", today)
    pipeline.set_next_action(conn, ids["Kite Learn (sample)"], "Ask for monthly user numbers", today + timedelta(days=3))
    market.set_input(conn, lumen, "customer_label", "SMEs with 5-50 employees in Turkey (fictional)")
    market.set_input(conn, lumen, "customers", "350000")
    market.set_input(conn, lumen, "price", "480")
    market.set_input(conn, lumen, "currency", "USD")
    market.set_input(conn, lumen, "serviceable_pct", "35")
    market.set_input(conn, lumen, "obtainable_pct", "4")
    market.add_competitor(conn, lumen, "Ledgerly (fictional)", description="Accounting software for accountants",
                          difference="Lumen is self-serve for business owners")
    market.add_competitor(conn, lumen, "BookBot (fictional)", description="Receipt scanning app",
                          difference="Lumen covers the full books, not only receipts")
    month = date(today.year, today.month, 1)
    periods = []
    for _ in range(6):
        month = (month - timedelta(days=1)).replace(day=1)
        periods.insert(0, month.strftime("%Y-%m"))
    for period, mrr, customers in zip(periods, [18000, 19500, 21800, 23900, 26100, 29400],
                                      [310, 335, 372, 401, 430, 468]):
        traction.add_metric(conn, lumen, "MRR", period, mrr, "USD", "company_reported")
        traction.add_metric(conn, lumen, "Paying customers", period, customers, None, "company_reported")
    # Fictional funding, milestones, team and risks: every value is invented and labelled as a sample.
    deck = "https://example.com/lumen/deck-sample"
    repo.update_startup(conn, lumen, {
        "target_customers": "Owners of small Turkish businesses without an in-house accountant (fictional)",
        "product": "Connects bank feeds and e-invoices, then keeps the books automatically (fictional)",
        "founded_year": "2023", "hq_city": "Istanbul"}, origin="import", claim_type="company_reported",
        source_url=deck, verified=False)
    funding.add_round(conn, lumen, "Pre-seed", "2023", None, None, "Angels (fictional)", "company_reported", deck)
    funding.add_round(conn, lumen, "Seed", "2025-04", 2500000, "USD", "Sample Ventures (fictional)",
                      "company_reported", deck)
    funding.add_event(conn, lumen, "2024-02", "Public launch (fictional)", "product", "company_reported", deck)
    funding.add_event(conn, lumen, "2025-09", "Bank partnership pilot (fictional)", "partnership",
                      "company_reported", deck)
    repo.add_founder(conn, lumen, "Sample Co-founder", "CTO", None, "Former payments engineer (fictional)")
    repo.add_evidence(conn, lumen, "positive", "Customer count grew every month in the sample period",
                      "company_reported", deck)
    repo.add_evidence(conn, lumen, "risk", "Depends on access to bank data feeds", "user_note",
                      basis="Product works only with connected bank accounts (sample deck)",
                      follow_up="Which banks are connected today, and on what contract terms?")
    repo.add_evidence(conn, lumen, "question", "What is monthly logo churn?", "user_note")
    for c in market.list_competitors(conn, lumen):
        market.update_competitor(conn, c["id"], target_customers="Accounting firms (fictional)"
                                 if c["name"].startswith("Ledgerly") else "Freelancers and micro shops (fictional)",
                                 business_model="B2B SaaS")
    # Real companies with full VC case-study memos (public facts, assumptions marked (est.)).
    from scoutai import examples
    examples.load(conn)


CSS = """
<style>
:root {--ink:#e4e4e7; --muted:#71717a; --paper:#0a0a0f; --card:#111118; --line:#27272a; --accent:#818cf8;
       --accent2:#34d399; --warn:#fbbf24; --surface:#1a1a24; --glow:rgba(129,140,248,.08);}

.block-container {padding-top: 3.4rem; padding-bottom: 5rem; max-width: 1200px;}
h1 {letter-spacing: -0.03em; line-height: 1.05 !important;}
h2, h3 {letter-spacing: -0.01em;}
h3 {margin-top: 0.8rem !important;}
div[data-testid="stCaptionContainer"] p {margin-bottom: 0.1rem; color: var(--muted);}
[data-testid="stMetricValue"] {font-variant-numeric: tabular-nums;}
.scout-row-title {font-weight: 600;}
[data-testid="stSidebarNav"] a span {font-weight: 500; letter-spacing: .01em;}
[data-testid="stExpander"] details {background: var(--card); border-color: var(--line);}

/* Hero band */
.hero {position: relative; overflow: hidden; border-radius: 16px; padding: 2rem 2.1rem 1.6rem; margin: 0 0 1.8rem;
  color: #e4e4e7; background: linear-gradient(135deg, #111118 0%, #1a1a2e 50%, #111118 100%);
  border: 1px solid var(--line);}
.hero::before {content: ''; position: absolute; top: -40%; right: -20%; width: 70%; height: 180%;
  background: radial-gradient(ellipse, rgba(129,140,248,.1) 0%, transparent 70%); pointer-events: none;}
.hero-top {display: flex; justify-content: space-between; align-items: flex-start; gap: 1.5rem;}
.hero .hero-title {font-weight: 600; font-size: 2.6rem; line-height: 1.02;
  letter-spacing: -0.03em; color: #fafafa; margin: 0; padding: 0;}
.hero .hero-sub {font-size: 1.05rem; line-height: 1.45; color: rgba(228,228,231,.6); margin: .55rem 0 0; max-width: 60ch;}
.hero .hero-sub.muted {font-style: italic; color: rgba(228,228,231,.4);}
.hero-date {color: rgba(228,228,231,.45); font-size: .9rem; white-space: nowrap; margin: .4rem 0 0;}
.hero a {color: inherit;}

/* Stage track (inside the hero) */
.track-wrap {display: flex; align-items: stretch; gap: 1.1rem; margin-top: 1.6rem;}
.track {display: flex; flex: 1; min-width: 0;}
.track .seg {flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: center;
  padding: .7rem .4rem .7rem 1.4rem; margin-right: -6px; background: rgba(255,255,255,.04); color: #e4e4e7;
  text-decoration: none; clip-path: polygon(0 0, calc(100% - 12px) 0, 100% 50%, calc(100% - 12px) 100%, 0 100%, 12px 50%);
  transition: background .15s ease;}
.track .seg:first-child {clip-path: polygon(0 0, calc(100% - 12px) 0, 100% 50%, calc(100% - 12px) 100%, 0 100%);
  border-radius: 10px 0 0 10px; padding-left: 1rem;}
.track .seg:last-child {clip-path: polygon(0 0, 100% 0, 100% 100%, 0 100%, 12px 50%); border-radius: 0 10px 10px 0; margin-right: 0;}
.track .n {font-size: 2.1rem; font-weight: 600; line-height: 1; font-variant-numeric: lining-nums tabular-nums;}
.track .l {font-size: .82rem; color: rgba(228,228,231,.5); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: .15rem;}
.track a.seg:hover {background: rgba(129,140,248,.15);}
.track a.seg:focus-visible, .track-off a:focus-visible, a.card:focus-visible {outline: 2px solid var(--accent); outline-offset: 2px;}
.track a.seg.empty .n {opacity: .3;}
.track-off {display: flex; flex-direction: column; justify-content: center; gap: .3rem; font-size: .85rem;}
.track-off a {color: rgba(228,228,231,.5) !important; text-decoration: none; white-space: nowrap;}
.track-off a:hover {color: var(--accent) !important;}
.track-off b {color: #fafafa; font-weight: 600; font-variant-numeric: tabular-nums;}

/* Profile hero */
.hero.profile {padding-bottom: 1.4rem;}
.hero-id {display: flex; gap: 1.3rem; align-items: center;}
.mono {flex: none; width: 86px; height: 86px; border-radius: 16px; display: grid; place-items: center;
  font-size: 2.3rem; font-weight: 600; color: #fafafa; background: var(--t);
  box-shadow: inset 0 0 0 1px rgba(255,255,255,.1);}
.hero.profile .hero-title {font-size: 2.4rem;}
.chips {display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .8rem;}
.chip {font-size: .8rem; padding: .22rem .7rem; border-radius: 999px; background: rgba(255,255,255,.06);
  color: rgba(228,228,231,.8); text-decoration: none; border: 1px solid rgba(255,255,255,.06);}
a.chip.link {border-color: rgba(129,140,248,.35); color: var(--accent) !important;}
a.chip.link:hover {background: rgba(129,140,248,.12);}
.mini .seg {padding-top: .42rem; padding-bottom: .42rem;}
.mini .seg .l {font-size: .82rem; margin: 0;}
.mini .seg.done {background: rgba(129,140,248,.15);}
.mini .seg.done .l {color: var(--accent);}
.mini .seg.now {background: var(--accent);}
.mini .seg.now .l {color: #0a0a0f; font-weight: 600;}
.mini.parked .seg .l {color: rgba(228,228,231,.25);}
.parked {font-size: .8rem; font-weight: 600; padding: .25rem .75rem; border-radius: 999px; background: rgba(255,255,255,.06);}
.parked.passed {color: #fca5a5; background: rgba(248,113,113,.15);}

/* Status pill (HTML views) */
.pill {display: inline-block; font-size: .76rem; font-weight: 600; padding: .16rem .62rem; border-radius: 999px;
  color: var(--c); background: color-mix(in srgb, var(--c) 15%, transparent);}

/* Company gallery */
.cards {display: grid; grid-template-columns: repeat(auto-fill, minmax(232px, 1fr)); gap: 1.1rem; margin: .4rem 0 1rem;}
a.card {display: flex; flex-direction: column; background: var(--card); border: 1px solid var(--line); border-radius: 14px;
  overflow: hidden; text-decoration: none !important; color: var(--ink) !important;
  transition: transform .16s ease, box-shadow .16s ease, border-color .16s ease;}
a.card:hover {transform: translateY(-3px); box-shadow: 0 20px 40px -20px rgba(0,0,0,.7); border-color: rgba(129,140,248,.3);}
.card-art {position: relative; height: 128px; background: var(--t); color: #fafafa;}
.mono.logo {background: var(--card); padding: 12px; box-shadow: inset 0 0 0 1px rgba(255,255,255,.08);}
.mono-img {width: 100%; height: 100%; object-fit: contain; border-radius: 8px;}
.card-logo {position: absolute; left: 1rem; bottom: .8rem; width: 58px; height: 58px; padding: 8px; border-radius: 14px;
  background: var(--card); box-shadow: 0 4px 14px -6px rgba(0,0,0,.6), inset 0 0 0 1px rgba(255,255,255,.08);}
.card-logo-img {width: 100%; height: 100%; object-fit: contain; display: block;}
.card-initials {position: absolute; left: 1rem; bottom: .55rem; font-size: 3rem; font-weight: 600; line-height: 1;}
.card-sector {position: absolute; right: .9rem; top: .8rem; font-size: .74rem; padding: .16rem .6rem; border-radius: 999px;
  background: rgba(0,0,0,.35); color: rgba(255,255,255,.85); backdrop-filter: blur(4px);}
.card-body {padding: .9rem 1rem 1.05rem; display: flex; flex-direction: column; gap: .45rem; flex: 1;}
.card-body h3 {font-size: 1.2rem !important; font-weight: 600; margin: 0 !important;
  padding: 0 !important; line-height: 1.15; color: #fafafa;}
.card-body p {font-size: .9rem; line-height: 1.4; color: var(--muted); margin: 0; flex: 1;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;}
.card-body .pill {align-self: flex-start;}
.card-meta {font-size: .78rem; color: var(--muted);}
.card-meta b {color: var(--accent); font-weight: 600;}

/* Today: quiet rows */
[class*="st-key-row_"] {border-bottom: 1px solid var(--line); padding: .2rem 0 .6rem;}
[class*="st-key-row_"] [data-testid="stPageLink"] p {font-weight: 600;}
[class*="st-key-due_list"] {background: var(--card); border-left: 3px solid var(--accent) !important;}

/* Brief and memo reading view */
[class*="st-key-brief_read"] {max-width: 72ch; background: var(--card);}
[class*="st-key-brief_read"] p, [class*="st-key-brief_read"] li {
  font-size: 1.1rem; line-height: 1.65; color: #d4d4d8;}

/* Profile dashboard: snapshot card */
[class*="st-key-snapshot_"] {background: var(--card);}
[class*="st-key-snapshot_"] h6 {font-size: .78rem !important; text-transform: uppercase; letter-spacing: .06em;
  color: var(--muted) !important; font-weight: 600 !important; padding: .2rem 0 .1rem !important;}
[class*="st-key-review_"] {background: rgba(251,191,36,.06); border-color: rgba(251,191,36,.2) !important;}

/* Key metric cards */
.kpis {display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .8rem; margin: .2rem 0 1.1rem;}
.kpi {background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: .85rem 1rem .8rem;
  display: flex; flex-direction: column; gap: .2rem; min-width: 0;}
.kpi-label {font-size: .74rem; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); font-weight: 600;}
.kpi-value {font-size: 2rem; font-weight: 600; line-height: 1.1; color: #fafafa;
  font-variant-numeric: lining-nums tabular-nums; overflow-wrap: anywhere;}
.kpi-value.long {font-family: inherit; font-size: 1rem; line-height: 1.35; padding-top: .3rem;}
.kpi-sub {font-size: .82rem; color: var(--muted);}
.kpi-foot {display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; margin-top: .25rem;}
.kpi-note {font-size: .74rem; color: var(--muted); line-height: 1.35; margin-top: .15rem;}
.kpi.missing {background: transparent; border-style: dashed;}
.kpi.missing .kpi-value {color: #3f3f46;}
.kpi a.src {font-size: .76rem; color: var(--accent); text-decoration: none; border-bottom: 1px solid rgba(129,140,248,.3);}
.kpi a.src:hover {border-bottom-color: var(--accent);}

/* Evidence types */
.ev {font-size: .7rem; font-weight: 600; padding: .1rem .5rem; border-radius: 999px; white-space: nowrap;}
.ev-sourced {color: #93c5fd; background: rgba(96,165,250,.12);}
.ev-company {color: #fde68a; background: rgba(251,191,36,.12);}
.ev-ai {color: #c4b5fd; background: rgba(167,139,250,.12);}
.ev-user {color: var(--muted); background: rgba(113,113,122,.12);}
.ev-verified {color: #6ee7b7; background: rgba(52,211,153,.12);}

/* Business model flow */
.flow {display: flex; align-items: stretch; gap: .5rem; margin: .2rem 0 1rem;}
.flow-box {flex: 1; min-width: 0; background: var(--card); border: 1px solid var(--line); border-radius: 12px;
  padding: .7rem .9rem;}
.flow-label {font-size: .72rem; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); font-weight: 600;}
.flow-text {font-size: .92rem; line-height: 1.4; margin-top: .2rem; color: #d4d4d8;}
.flow-text .muted {color: #3f3f46; font-style: italic;}
.flow-arrow {display: flex; align-items: center; color: var(--accent); font-size: 1.3rem;}

@media (max-width: 1000px) {.kpis {grid-template-columns: repeat(2, minmax(0, 1fr));}}

@media (max-width: 760px) {
  .flow {flex-direction: column;}
  .flow-arrow {transform: rotate(90deg); justify-content: center;}
  .hero {padding: 1.4rem 1.2rem 1.2rem; border-radius: 12px;}
  .hero .hero-title, .hero.profile .hero-title {font-size: 2.1rem;}
  .hero-top {flex-direction: column; gap: .3rem;}
  .hero-id {align-items: flex-start;}
  .mono {width: 60px; height: 60px; font-size: 1.6rem; border-radius: 12px;}
  .track-wrap {flex-direction: column; gap: .5rem;}
  .track .seg {padding-left: 1.05rem;}
  .track .n {font-size: 1.45rem;}
  .track .l {font-size: .7rem;}
  .track-off {flex-direction: row; gap: 1rem;}
}
@media (prefers-reduced-motion: reduce) {.track .seg, a.card {transition: none;} a.card:hover {transform: none;}}
</style>
"""
