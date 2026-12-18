# ScoutAI

A startup scouting workspace for venture work: discover companies, research them with controlled AI, keep collections, move them through a pipeline, compare them, and draft investment briefs.

Python + Streamlit + SQLite. No account or AI key is needed for anything except AI research.

## Run

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m streamlit run app.py
```

Optional: copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY` to turn on AI research. Data lives in `data/scoutai.db` (override with `SCOUTAI_DB`).

Try the research review flow without a key or any cost by setting `SCOUTAI_DEMO_PROVIDER=1`. The results are fake and labelled as such.

## Public demo

Set `SCOUTAI_PUBLIC_DEMO=1` to run a shared demo (for example on Streamlit Community Cloud): it starts with fictional companies, and visitors see a notice that data is shared and resets on restart. AI features use the offline demo provider until a browser session turns on **live AI research** in the sidebar, in one of two ways:

- **Access code** (for you): add `ANTHROPIC_API_KEY` and `SCOUTAI_ACCESS_CODE` to the app's secrets. Entering the code unlocks the server's key for that browser session only. Without the code the key is never used, so visitors cannot spend your credits. After 5 wrong codes the session is locked until reload.
- **Own key** (for anyone): a visitor pastes their own Anthropic key. It is kept in that session's memory only, never written to the database or shown to others.

Streamlit Community Cloud secrets (app → Settings → Secrets):

```toml
SCOUTAI_PUBLIC_DEMO = "1"
ANTHROPIC_API_KEY = "sk-ant-..."
SCOUTAI_ACCESS_CODE = "a long random phrase"
```

Use a long, random access code, and set a monthly spend limit on the key in the Anthropic Console. Data on Community Cloud is not durable: research results are lost when the app restarts.

## Tests

```powershell
.venv\Scripts\python -m pytest -q
```

No test makes a network or paid API call.

## Layout

| Path | What it holds |
|---|---|
| `scoutai/db.py` | Schema and safe migrations. Migrations only add tables and columns, write a backup first, and map legacy status names |
| `scoutai/repo.py` | Startups, founders, evidence, sources, collections, field provenance, duplicate detection |
| `scoutai/pipeline.py` | Statuses, history, next actions, home-screen queues |
| `scoutai/thesis.py` | Scouting profiles and fit checks (match / no match / unknown; no scores) |
| `scoutai/providers.py` | Anthropic provider (web search + structured output), offline demo provider |
| `scoutai/research.py` | Run controls, validation, review and acceptance of proposals |
| `scoutai/brief.py` | Investment brief and comparison, built from the record (no AI) |
| `scoutai/market.py` | Competitors and bottom-up market sizing (TAM = customers x annual price; SAM/SOM from your shares) |
| `scoutai/traction.py` | Monthly traction metrics and computed growth (month on month, compound monthly, year on year) |
| `scoutai/checks.py` | Consistency checks: conflicts between claims and data, unverified claims, gaps |
| `scoutai/templates.py` | Memo formats: standard, VC case study, or the structure of a pasted sample |
| `scoutai/returns.py` | Deal terms and exit math (ownership, MOIC, IRR) |
| `scoutai/examples.py` | Borusan Ventures example deals with memos |
| `scoutai/cvc.py` | Corporate VC lens: pilot candidates, portfolio neighbours, known co-investors |
| `scoutai/csv_io.py` | CSV export, and CSV import with duplicate review |
| `ui/` | Streamlit pages |

## Automations

- **From a link** (Companies → Add a startup): paste a website and the profile is created from the page's own title and description, which costs nothing. With a key, ScoutAI can also fill sector, stage, product and founders as proposals for you to review.
- **Batch research** (select rows → Research, or Collections → Research all): researches many companies one after another. You set a maximum number of companies and see a cost estimate first. Companies researched recently are skipped, and the batch stops after repeated failures.
- **AI memo** (profile → Brief): an investment memo written only from the facts in the record, with numbered sources. Citations to sources that don't exist are removed, and figures not found in the record are flagged. If the profile hasn't changed since the last memo, writing it again needs explicit confirmation.

## Analysis

- **Traction** (profile → Traction): enter monthly figures from the deck or data room. Growth is computed, and missing months are never filled in.
- **Market & rivals** (profile → Market & rivals): a bottom-up market size calculator, a competitor list, and an optional AI run ("Competitors & market") that proposes competitors and source-backed customer counts and prices for review. Market numbers without a source are dropped.
- **Consistency checks** (top of each profile): flags where claims and data disagree, claims that rest only on the company's word, and gaps such as no competitors. Conflicts also appear in the brief, the AI memo and the comparison.

## Fund workflow

- **Memo formats** (profile → Brief → Memo setup): the AI memo can follow ScoutAI's standard sections, the **VC case study** format (summary, a recommendation with what you like and what worries you, a short verdict on market, traction, product and margins, team, strategic fit and next steps, then the exit case), or **your fund's sample**: paste any memo and the AI copies its structure, never its facts. Grounding rules are the same in every format, and every format is written in a plain analyst's voice (first person, full sentences, no ✔ / ✘, em dashes or stock phrases).
- **PDF download** (profile → Brief → Download PDF): any brief or memo as a plain memo-style PDF: serif type, a To / From / Date / Re block (fund name from the corporate lens, your name from Memo setup) and no colours. Built locally with ReportLab; no AI call. Fonts: Liberation Serif, bundled under the SIL Open Font License.
- **Deal terms** (Memo setup): enter check size, post-money, dilution, years and three exit values. Ownership, proceeds, MOIC, IRR and the exit needed for 10x are computed by ScoutAI; the memo only quotes them, marked (est.).
- **Corporate VC lens** (Settings, and the Corporate fit tab): for a corporate fund, list the parent company's businesses, the portfolio and known co-investors. Each profile shows which business could pilot the startup and the words that matched, the closest portfolio companies, and which investors in its rounds the fund already knows. No score, and a thin record shows as not enough data. A Borusan Ventures preset is included. The lens feeds the memo's Strategic fit section.
- **Example deals** (Settings, or Home when empty): Flai (portfolio follow-on), Ironloop (new seed) and HAPTOS (pre-seed), loaded with profiles, founders, rounds, risks, competitors, deal terms, VC case-study memos and IC questions. Tagged “example”.
- **IC prep** (profile → Brief): the five hardest questions a partner would ask (valuation, competition, strategic fit, team, exit), answered from the record; where the record can't answer, it says what to find out.

## AI research rules

- Research starts only from the **Start** button. Page loads and reruns never start it, and the run is recorded before the request goes out, so a double click or a second tab cannot run it twice.
- If the same depth ran in the last 14 days, the results are reused. Running again needs an explicit "Run again anyway".
- Findings become **proposals**. Nothing changes the record until you accept a proposal. Fields you entered or verified are protected and need an explicit override.
- Revenue, funding, customer counts, headcount and founder credentials are dropped unless they cite a page the search actually retrieved. Each dropped claim is listed in the run history as unknown.
- Every claim is labelled as a sourced fact, company-reported, or AI interpretation.
