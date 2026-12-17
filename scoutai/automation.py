"""Automations on top of the research workflow:

- create_from_link: paste a website link → a profile is created from the page's own
  title/description (free), optionally followed by AI research (paid, explicit).
- plan_batch / run_batch: research many companies in one explicit action, with a cap,
  skipping recent/in-progress ones and stopping early on credential problems.
- generate_memo: an AI-written investment memo that may only use facts from the record;
  citations and figures are checked afterwards.

Every paid call still goes through an explicit button and a recorded run row.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import urllib.request
from urllib.parse import urlparse
from datetime import date
from html.parser import HTMLParser

from . import repo, research
from .db import now_iso
from .providers import ProviderError, redact

# --- link → profile ---------------------------------------------------------------


class _MetaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta: dict[str, str] = {}
        self._in_title = False
        self.title = ""

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or "").lower()
            if key and a.get("content") and key not in self.meta:
                self.meta[key] = a["content"].strip()

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise ValueError("Paste a website link.")
    if "://" not in url:
        url = "https://" + url
    if not repo.domain_of(url) or "." not in repo.domain_of(url):
        raise ValueError("That doesn't look like a website link.")
    return url


def parse_meta(html: str) -> dict:
    p = _MetaParser()
    try:
        p.feed(html)
    except Exception:
        pass
    m = p.meta
    return {
        "title": " ".join(p.title.split()),
        "site_name": m.get("og:site_name", ""),
        "description": m.get("og:description") or m.get("description") or m.get("twitter:description") or "",
    }


def _check_public(url: str) -> None:
    """Refuse addresses on this machine or a private network, so a pasted link can't probe them."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Only http(s) links can be read.")
    for info in socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)):
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise ValueError("That address is not a public website.")


class _PublicOnlyRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_page_meta(url: str, timeout: float = 8.0) -> dict:
    """Free, no-AI read of the page's own title and description."""
    _check_public(url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ScoutAI link preview)"})
    opener = urllib.request.build_opener(_PublicOnlyRedirects)
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read(600_000)
        charset = resp.headers.get_content_charset() or "utf-8"
        final_url = resp.geturl()
    meta = parse_meta(raw.decode(charset, errors="replace"))
    meta["final_url"] = final_url
    return meta


def guess_name(meta: dict, url: str) -> tuple[str, bool]:
    """Returns (name, from_page). Falls back to the domain when the page gives nothing usable."""
    if meta.get("site_name"):
        return meta["site_name"][:80], True
    title = meta.get("title") or ""
    parts = [p.strip() for p in re.split(r"\s+[|–—:-]\s+|\s+·\s+", title) if p.strip()]
    if parts:
        dom = (repo.domain_of(url) or "").split(".")[0].lower()
        matching = [p for p in parts if dom and dom in p.lower().replace(" ", "")]
        best = (matching or sorted(parts, key=len))[0]
        if 1 < len(best) <= 60:
            return best, True
    dom = (repo.domain_of(url) or "company").split(".")[0]
    return dom[:1].upper() + dom[1:], False


def create_from_link(conn, url: str, fetcher=fetch_page_meta) -> dict:
    """Create a profile from a website link. Returns {'id', 'created', 'name', 'note'}."""
    url = normalize_url(url)
    dupes = repo.find_duplicates(conn, None, url)
    if dupes["exact"]:
        m = dupes["exact"][0]
        return {"id": m["id"], "created": False, "name": m["name"], "note": f"Already in ScoutAI ({m['reason']})."}
    note = ""
    try:
        meta = fetcher(url)
    except Exception as e:
        meta = {}
        note = f"Couldn't read the page ({type(e).__name__}); created from the link only."
    name, from_page = guess_name(meta, url)
    # A name from the page could still match an existing record under another domain.
    dupes = repo.find_duplicates(conn, name, None)
    if dupes["exact"] and from_page:
        m = dupes["exact"][0]
        return {"id": m["id"], "created": False, "name": m["name"], "note": f"Already in ScoutAI ({m['reason']})."}
    desc = repo.clean(meta.get("description"))
    if desc and len(desc) > 240:
        desc = desc[:237].rstrip() + "…"
    sid = repo.create_startup(conn, {"name": name, "website": url, "one_liner": desc}, origin="link")
    with conn:
        conn.execute("UPDATE field_meta SET origin=?, claim_type=?, source_url=? WHERE startup_id=? AND field='name'",
                     ("link" if from_page else "placeholder", "company_reported" if from_page else None,
                      url if from_page else None, sid))
        if desc:
            conn.execute("UPDATE field_meta SET claim_type='company_reported', source_url=? "
                         "WHERE startup_id=? AND field='one_liner'", (url, sid))
    repo.add_source(conn, sid, url, title=meta.get("title") or None, note="Company website")
    if not desc and not note:
        note = "The page has no description; run research or fill it in."
    return {"id": sid, "created": True, "name": name, "note": note}


# --- batch research ---------------------------------------------------------------------

def plan_batch(conn, startup_ids, mode: str, provider, force: bool = False) -> list[dict]:
    plan = []
    for sid in startup_ids:
        s = repo.get_startup(conn, sid)
        if not s:
            continue
        try:
            research.check_can_start(conn, sid, mode, provider, force)
            plan.append({"id": sid, "name": s["name"], "run": True, "reason": ""})
        except research.ResearchBlocked as b:
            reason = {"recent": "researched recently", "in_progress": "already running",
                      "credentials": "no API key"}.get(b.kind, b.kind)
            plan.append({"id": sid, "name": s["name"], "run": False, "reason": reason})
    return plan


def run_batch(conn, startup_ids, mode: str, provider, force: bool = False, limit: int = 10,
              on_progress=None, max_consecutive_failures: int = 3) -> dict:
    """Run research sequentially for up to ``limit`` companies. Each run is an ordinary
    recorded run, so all single-run guarantees (no duplicates, review before apply) hold."""
    todo = [p for p in plan_batch(conn, startup_ids, mode, provider, force) if p["run"]][:max(0, int(limit))]
    out = {"planned": len(todo), "succeeded": 0, "partial": 0, "failed": 0, "skipped": 0, "stopped": None,
           "proposals": 0}
    consecutive = 0
    for i, p in enumerate(todo, 1):
        ok, reason = provider.available()
        if not ok:
            out["stopped"] = reason
            break
        try:
            run_id = research.start_research(conn, p["id"], mode, provider, force=force)
        except research.ResearchBlocked:
            out["skipped"] += 1
            continue
        run = conn.execute("SELECT status, error FROM research_runs WHERE id=?", (run_id,)).fetchone()
        status = run["status"]
        out[status if status in ("succeeded", "partial", "failed") else "failed"] += 1
        out["proposals"] += conn.execute("SELECT COUNT(*) FROM research_proposals WHERE run_id=?", (run_id,)).fetchone()[0]
        if on_progress:
            on_progress(i, len(todo), p["name"], status)
        if status == "failed":
            consecutive += 1
            if "API key" in (run["error"] or "") or consecutive >= max_consecutive_failures:
                out["stopped"] = f"Stopped after repeated failures. Last error: {run['error']}"
                break
        else:
            consecutive = 0
    return out


# --- AI investment memo -------------------------------------------------------------------

_CLAIM_WORDS = {"company_reported": "company-reported", "ai_interpretation": "AI interpretation – unverified",
                "sourced_fact": "sourced", "user_note": "scout's note"}


def memo_context(conn, startup_id: int) -> tuple[str, list[str], str]:
    """Facts from the record, numbered by source. Returns (prompt, source_urls, context_hash)."""
    from . import thesis  # local import avoids a cycle at module import

    s = repo.get_startup(conn, startup_id)
    meta = repo.field_meta(conn, startup_id)
    sources: list[str] = []

    def ref(url):
        if not url:
            return ""
        if url not in sources:
            sources.append(url)
        return f" [{sources.index(url) + 1}]"

    def label(claim, verified=False):
        if verified:
            return " (verified by the scout)"
        return f" ({_CLAIM_WORDS[claim]})" if claim in _CLAIM_WORDS else ""

    lines = [f"Company: {s['name']}", f"Pipeline status: {s.get('status')}", "", "Facts:"]
    for f in repo.FIELD_LABELS:
        if f in {"name", "status", "next_action", "next_action_due", "tags", "notes", "last_verified_at"}:
            continue
        v = repo.clean(s.get(f))
        if v:
            m = meta.get(f, {})
            lines.append(f"- {repo.FIELD_LABELS[f]}: {v}{label(m.get('claim_type'), bool(m.get('verified')))}{ref(m.get('source_url'))}")
    founders = repo.list_founders(conn, startup_id)
    lines.append("\nFounders:" if founders else "\nFounders: none recorded")
    for fd in founders:
        bits = "; ".join(x for x in [fd.get("role"), fd.get("experience"), fd.get("education")] if x)
        lines.append(f"- {fd['name']}: {bits or 'background unknown'}{label(fd.get('claim_type'))}"
                     f"{ref(fd.get('source_url') or fd.get('profile_url'))}")
    for kind, title in (("positive", "Positive signals"), ("risk", "Risks"), ("question", "Open questions")):
        items = repo.list_evidence(conn, startup_id, kind)
        lines.append(f"\n{title}:" if items else f"\n{title}: none recorded")
        for e in items:
            lines.append(f"- {e['text']}{label(e['claim_type'])}{ref(e['source_url'])}")
    lines += _analysis_lines(conn, startup_id, ref, label)
    from . import cvc, returns
    lines += cvc.context_lines(conn, startup_id)
    lines += returns.context_lines(conn, startup_id)
    if s.get("notes"):
        lines.append(f"\nScout's notes: {s['notes']}")
    fit = thesis.evaluate_fit(s, thesis.active_profile(conn))
    if fit["checks"]:
        lines.append(f"\nThesis fit: {fit['summary']}")
    if s.get("next_action"):
        lines.append(f"Scout's planned next action: {s['next_action']}")
    missing = repo.missing_fields(s, founders)
    if missing:
        lines.append("Unknown fields: " + ", ".join(repo.FIELD_LABELS.get(m, m) for m in missing))
    lines.append("\nSources:")
    lines += [f"[{i}] {u}" for i, u in enumerate(sources, 1)] or ["(none)"]
    prompt = "\n".join(lines)
    from . import templates
    style = templates.get_choice(conn)
    style += "|" + templates.get_custom(conn) if style == "custom" else ""
    return prompt, sources, hashlib.sha256((prompt + "|" + style).encode()).hexdigest()[:16]


def _analysis_lines(conn, startup_id: int, ref, label) -> list[str]:
    """Market sizing, competitors, traction and consistency checks, as labelled facts."""
    from . import checks, market, traction

    lines = []
    inputs = market.get_inputs(conn, startup_id)
    size = market.compute(inputs)
    cur = size["currency"]
    basis = {"user_note": "the scout's assumption", "sourced_fact": "sourced fact",
             "company_reported": "company-reported", "ai_interpretation": "AI interpretation"}
    if inputs:
        lines.append("\nMarket sizing (bottom-up estimate: potential customers x annual price; SAM and SOM apply "
                     "the scout's shares):")
        for key in ("customer_label", "customers", "price", "serviceable_pct", "obtainable_pct"):
            i = inputs.get(key)
            if not i:
                continue
            value = i["value"]
            if key == "customers":
                value = f"{float(value):,.0f}"
            elif key == "price":
                value = f"{market.fmt_money(float(value), cur)} per year ({float(value):,.0f} {cur})"
            elif key in market.PCT_INPUTS:
                value = f"{value}%"
            lines.append(f"- {market.INPUT_LABELS[key]}: {value} ({basis.get(i.get('claim_type'), 'unlabelled')})"
                         f"{ref(i.get('source_url'))}")
        if size["tam"] is not None:
            result = f"TAM {market.fmt_money(size['tam'], cur)}"
            if size["sam"] is not None:
                result += f", SAM {market.fmt_money(size['sam'], cur)}"
            if size["som"] is not None:
                result += f", SOM {market.fmt_money(size['som'], cur)}"
            lines.append(f"- Computed result: {result}")
        if size["missing"]:
            lines.append("- Not yet known: " + ", ".join(m.lower() for m in size["missing"]))
    else:
        lines.append("\nMarket sizing: not done")

    comps = market.list_competitors(conn, startup_id)
    lines.append("\nCompetitors:" if comps else "\nCompetitors: none recorded")
    for c in comps:
        bits = "; ".join(x for x in [c.get("description"), c.get("difference") and f"difference: {c['difference']}"]
                         if x)
        lines.append(f"- {c['name']}" + (f": {bits}" if bits else "") + label(c.get("claim_type"))
                     + ref(c.get("source_url")))

    sums = traction.summaries(conn, startup_id)
    lines.append("\nTraction data:" if sums else "\nTraction data: none recorded")
    for name, sm in sums.items():
        pts = traction.list_metrics(conn, startup_id, name)
        series = ", ".join(f"{p['period']}: {p['value']:,.0f}{(' ' + p['unit']) if p.get('unit') else ''}"
                           for p in pts[-6:])
        growth = []
        if sm["mom"] is not None:
            growth.append(f"{traction.fmt_pct(sm['mom'])} month on month")
        if sm["cmgr"] is not None and sm["months"] >= 2:
            growth.append(f"{traction.fmt_pct(sm['cmgr'])} compound monthly over {sm['months']} months")
        if sm["yoy"] is not None:
            growth.append(f"{traction.fmt_pct(sm['yoy'])} year on year")
        claims = {p["claim_type"] for p in pts}
        tag = label("company_reported") if claims == {"company_reported"} else ""
        srcs = "".join(ref(u) for u in dict.fromkeys(p.get("source_url") for p in pts) if u)
        lines.append(f"- {name}: {series}{tag}{srcs}" + (f"; computed growth: {'; '.join(growth)}" if growth else ""))

    findings = checks.run_checks(conn, startup_id)
    if findings:
        lines.append("\nConsistency checks (computed by ScoutAI):")
        lines += [f"- {f['level']}: {f['text']}" for f in findings]
    return lines


_NUM = re.compile(r"(?<![\[\w])(?:[$€£₺]\s?)?\d[\d.,]*\s?(?:%|[kKmMbB]n?\b|million\b|billion\b|bn\b)?")


def check_memo(memo: str, context: str, n_sources: int) -> tuple[str, list[str]]:
    """Remove citations to sources that don't exist and list figures absent from the record."""
    warnings = []

    def fix(m):
        nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
        good = [n for n in nums if 1 <= n <= n_sources]
        if len(good) != len(nums):
            bad = ", ".join(str(n) for n in nums if n not in good)
            warnings.append(f"Removed a citation to source {bad}, which doesn't exist.")
        return "[" + ", ".join(map(str, good)) + "]" if good else ""

    memo = re.sub(r"\[(\d+(?:\s*,\s*\d+)*)\]", fix, memo)
    ctx_digits = re.sub(r"[^\d]", " ", context)
    ctx_numbers = set(ctx_digits.split())
    flagged = []
    for m in _NUM.finditer(memo):
        token = m.group(0).strip()
        digits = re.sub(r"[^\d]", "", token)
        if not digits or (len(digits) < 2 and not re.search(r"[%$€£₺kKmMbB]", token)):
            continue
        groups = re.findall(r"\d+", token)
        if not all(g in ctx_numbers for g in groups) and token not in flagged:
            flagged.append(token)
    if flagged:
        warnings.append("Figures not found in the record: " + ", ".join(flagged) + ".")
    return memo, warnings


def latest_memo_run(conn, startup_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM research_runs WHERE startup_id=? AND mode='memo' ORDER BY id DESC LIMIT 1",
                     (startup_id,)).fetchone()
    return dict(r) if r else None


def check_can_memo(conn, startup_id: int, provider, force: bool = False) -> None:
    ok, reason = provider.available()
    if not ok:
        raise research.ResearchBlocked("credentials", reason)
    running = conn.execute("SELECT 1 FROM research_runs WHERE startup_id=? AND mode='memo' AND status='running'",
                           (startup_id,)).fetchone()
    if running:
        raise research.ResearchBlocked("in_progress", "An AI memo is already being written for this company.")
    if not force:
        _, _, h = memo_context(conn, startup_id)
        last = conn.execute("""SELECT * FROM research_runs WHERE startup_id=? AND mode='memo'
                               AND status IN ('succeeded','partial') ORDER BY id DESC LIMIT 1""", (startup_id,)).fetchone()
        if last and json.loads(last["notes"] or "{}").get("context_hash") == h:
            raise research.ResearchBlocked("recent", "Nothing in the profile changed since the last AI memo, so "
                                                     "writing it again would give the same input.", dict(last))


def generate_memo(conn, startup_id: int, provider, force: bool = False) -> int:
    """Write an AI memo into the brief. Must only be called from an explicit user action."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        check_can_memo(conn, startup_id, provider, force)
        run_id = conn.execute(
            "INSERT INTO research_runs (startup_id, mode, provider, model, status, started_at) VALUES (?,?,?,?,?,?)",
            (startup_id, "memo", provider.name, getattr(provider, "model", None), "running", now_iso())).lastrowid
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    prompt, sources, h = memo_context(conn, startup_id)

    def finish(status, error=None, notes=None, result=None):
        with conn:
            conn.execute("""UPDATE research_runs SET status=?, finished_at=?, error=?, notes=?, input_tokens=?,
                            output_tokens=?, model=COALESCE(?, model) WHERE id=?""",
                         (status, now_iso(), redact(error) if error else None, json.dumps(notes or {}),
                          result.input_tokens if result else None, result.output_tokens if result else None,
                          result.model if result else None, run_id))

    from . import templates
    system, extra, style_label = templates.build(conn)
    try:
        result = provider.write_memo(prompt) if system is None else provider.write_memo(prompt + extra, system=system)
    except ProviderError as e:
        finish("failed", e.user_message)
        return run_id
    except Exception as e:
        finish("failed", f"Unexpected error ({type(e).__name__}). Nothing was saved.")
        return run_id

    memo, warnings = check_memo(result.data.get("memo", ""), prompt, len(sources))
    memo = templates.format_verdicts(memo)
    s = repo.get_startup(conn, startup_id)
    style_note = "" if system is None else f" · {style_label} format"
    parts = [f"# {s['name']} — Investment memo",
             f"_AI-drafted {date.today().isoformat()} from the ScoutAI record only{style_note} · figures marked "
             f"(est.) are the scout's assumptions · review before sharing_" if system else
             f"_AI-drafted {date.today().isoformat()} from the ScoutAI record only · review before sharing_", "",
             memo.strip()]
    if warnings:
        parts += ["", "> **Check before sharing:** " + " ".join(warnings)]
    if result.partial:
        parts += ["", "> The memo was cut off at the length limit."]
    if sources:
        parts += ["", "## Sources"] + [f"{i}. {u}" for i, u in enumerate(sources, 1)]
    from . import brief
    brief.save_brief(conn, startup_id, "\n".join(parts) + "\n", generated=True)
    finish("partial" if result.partial else "succeeded", result.partial_reason,
           {"context_hash": h, "warnings": warnings}, result)
    return run_id


# --- IC prep: the hardest partner questions ----------------------------------------------

IC_SYSTEM = """You are a skeptical partner on {fund}'s investment committee. A scout is bringing this company.
Using ONLY the facts provided (and the scout's memo, if given), write the five hardest questions you would ask,
one each on: valuation and deal terms, competition, {fit_topic}, team, and exit.
Answer each the way a well-prepared scout would, using only the facts, with their bracketed source numbers.
Where the record cannot answer, the answer starts with "Not in the record yet:" and says what to find out in diligence.
Format exactly, with no other text:
Q: <question, under 25 words>
A: <answer, under 60 words>"""
IC_MAX = 5


def parse_ic(text: str) -> list[dict]:
    items, current = [], None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if line[:2].upper() == "Q:":
            current = {"q": line[2:].strip(), "a": ""}
            items.append(current)
        elif line[:2].upper() == "A:" and current is not None:
            current["a"] = line[2:].strip()
        elif current is not None and line and current["a"]:
            current["a"] += " " + line
    return [i for i in items if i["q"]][:IC_MAX]


def latest_ic(conn, startup_id: int) -> dict | None:
    r = conn.execute("""SELECT * FROM research_runs WHERE startup_id=? AND mode='ic'
                        ORDER BY id DESC LIMIT 1""", (startup_id,)).fetchone()
    if not r:
        return None
    run = dict(r)
    run["questions"] = json.loads(run["notes"] or "{}").get("questions", [])
    return run


def generate_ic(conn, startup_id: int, provider) -> int:
    """Write IC questions for a company. Must only be called from an explicit user action."""
    from . import brief, cvc
    ok, reason = provider.available()
    if not ok:
        raise research.ResearchBlocked("credentials", reason)
    if conn.execute("SELECT 1 FROM research_runs WHERE startup_id=? AND mode='ic' AND status='running'",
                    (startup_id,)).fetchone():
        raise research.ResearchBlocked("in_progress", "IC questions are already being written for this company.")
    with conn:
        run_id = conn.execute(
            "INSERT INTO research_runs (startup_id, mode, provider, model, status, started_at) VALUES (?,?,?,?,?,?)",
            (startup_id, "ic", provider.name, getattr(provider, "model", None), "running", now_iso())).lastrowid
    prompt, sources, _ = memo_context(conn, startup_id)
    saved = brief.get_brief(conn, startup_id)
    if saved:
        prompt += "\n\nThe scout's current memo (for context; its claims are only as good as the facts above):\n" \
                  + saved["content"][:8000]
    lens = cvc.get_lens(conn)
    system = IC_SYSTEM.format(fund=(lens or {}).get("name") or "the fund",
                              fit_topic=f"strategic fit with {lens.get('parent')}" if lens else "why this fund")
    try:
        result = provider.write_memo(prompt, system=system)
        questions = parse_ic(result.data.get("memo", ""))
        if not questions:
            raise ProviderError("The questions could not be read. Nothing was saved.")
    except ProviderError as e:
        with conn:
            conn.execute("UPDATE research_runs SET status='failed', finished_at=?, error=? WHERE id=?",
                         (now_iso(), e.user_message, run_id))
        return run_id
    except Exception as e:
        with conn:
            conn.execute("UPDATE research_runs SET status='failed', finished_at=?, error=? WHERE id=?",
                         (now_iso(), f"Unexpected error ({type(e).__name__}). Nothing was saved.", run_id))
        return run_id
    with conn:
        conn.execute("""UPDATE research_runs SET status='succeeded', finished_at=?, notes=?, input_tokens=?,
                        output_tokens=?, model=COALESCE(?, model) WHERE id=?""",
                     (now_iso(), json.dumps({"questions": questions, "sources": sources}), result.input_tokens,
                      result.output_tokens, result.model, run_id))
    return run_id
