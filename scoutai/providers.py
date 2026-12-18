"""AI research providers.

Only the Anthropic API is used (no new paid services). A provider never writes
to the database: it returns a structured result that ``research.py`` validates
and turns into proposals the user reviews.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

DEFAULT_MODEL = "claude-opus-5-5"

RESEARCHABLE_FIELDS = ["name", "one_liner", "description", "sector", "geography", "hq_city", "stage", "business_model",
                       "founded_year", "product", "target_customers", "traction", "funding_history", "total_raised",
                       "last_round", "revenue", "customers", "employees", "why_now", "linkedin_url", "website"]

CLAIM_TYPES = ["sourced_fact", "company_reported", "ai_interpretation"]

_SOURCE_LIST = {"type": "array", "items": {"type": "string"}}

# Canonical metric kinds the model may report. The display name is derived from the kind and the
# period (e.g. revenue + "2025" -> "Revenue (annual)"), so charts never mix definitions.
METRIC_KINDS = ["revenue", "arr", "mrr", "gmv", "paying_customers", "users", "employees", "revenue_growth", "other"]
EVENT_KIND_ENUM = ["founding", "product", "partnership", "team", "customer", "other"]

OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "fields", "founders", "signals", "unknowns", "open_questions"],
    "properties": {
        "summary": {"type": "string"},
        "fields": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["field", "value", "claim_type", "source_urls", "evidence_quote"],
            "properties": {
                "field": {"type": "string", "enum": RESEARCHABLE_FIELDS},
                "value": {"type": "string"},
                "claim_type": {"type": "string", "enum": CLAIM_TYPES},
                "source_urls": _SOURCE_LIST,
                "evidence_quote": {"type": "string"},
            }}},
        "founders": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["name", "role", "education", "experience", "profile_url", "claim_type", "source_urls"],
            "properties": {
                "name": {"type": "string"}, "role": {"type": "string"}, "education": {"type": "string"},
                "experience": {"type": "string"}, "profile_url": {"type": "string"},
                "claim_type": {"type": "string", "enum": CLAIM_TYPES}, "source_urls": _SOURCE_LIST,
            }}},
        "signals": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["kind", "text", "claim_type", "source_urls"],
            "properties": {
                "kind": {"type": "string", "enum": ["positive", "risk"]}, "text": {"type": "string"},
                "claim_type": {"type": "string", "enum": CLAIM_TYPES}, "source_urls": _SOURCE_LIST,
            }}},
        "metrics": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["metric", "label", "value", "unit", "period", "claim_type", "source_urls", "evidence_quote"],
            "properties": {
                "metric": {"type": "string", "enum": METRIC_KINDS}, "label": {"type": "string"},
                "value": {"type": "number"}, "unit": {"type": "string"}, "period": {"type": "string"},
                "claim_type": {"type": "string", "enum": CLAIM_TYPES}, "source_urls": _SOURCE_LIST,
                "evidence_quote": {"type": "string"},
            }}},
        "funding_rounds": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["round", "date", "amount", "currency", "investors", "claim_type", "source_urls",
                         "evidence_quote"],
            "properties": {
                "round": {"type": "string"}, "date": {"type": "string"},
                "amount": {"anyOf": [{"type": "number"}, {"type": "null"}]}, "currency": {"type": "string"},
                "investors": {"type": "array", "items": {"type": "string"}},
                "claim_type": {"type": "string", "enum": CLAIM_TYPES}, "source_urls": _SOURCE_LIST,
                "evidence_quote": {"type": "string"},
            }}},
        "events": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["date", "title", "kind", "claim_type", "source_urls"],
            "properties": {
                "date": {"type": "string"}, "title": {"type": "string"},
                "kind": {"type": "string", "enum": EVENT_KIND_ENUM},
                "claim_type": {"type": "string", "enum": CLAIM_TYPES}, "source_urls": _SOURCE_LIST,
            }}},
        "risks": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["risk", "basis", "question", "claim_type", "source_urls"],
            "properties": {
                "risk": {"type": "string"}, "basis": {"type": "string"}, "question": {"type": "string"},
                "claim_type": {"type": "string", "enum": CLAIM_TYPES}, "source_urls": _SOURCE_LIST,
            }}},
        "unknowns": {"type": "array", "items": {"type": "string"}},
        "open_questions": {"type": "array", "items": {"type": "string"}},
    },
}
OUTPUT_SCHEMA["required"] = OUTPUT_SCHEMA["required"] + ["metrics", "funding_rounds", "events", "risks"]

SYSTEM_PROMPT = """You are a research assistant for a venture capital scout evaluating an early-stage startup.
Use web search to find public information about the company named by the user, then return JSON matching the schema.

Rules:
- Never guess or estimate revenue, funding amounts, investors, customer counts, employee counts, or founder credentials. If a source does not state it, leave it out and list it in "unknowns".
- Every entry in "fields", "founders" and "signals" must list the URLs of the pages you actually read that support it, in "source_urls". Only use URLs returned by your searches or fetches.
- claim_type: "sourced_fact" = stated by an independent source (press, registry, investor announcement); "company_reported" = stated by the company itself (its website, press release, founder post); "ai_interpretation" = your own synthesis (e.g. sector label, one-liner, why-now reasoning). Interpretations must not contain numbers that are not in a source.
- evidence_quote: a short quote (under 25 words) from the source supporting the value, or "" for interpretations.
- Be concise: values are one or two sentences. Use "" rather than "unknown" placeholders - just omit the entry.
- If you cannot find the company or results are ambiguous (several companies with this name), say so in "summary" and return only what you are confident is the right company.
- Focus on fields listed as unknown in the request; for fields already known, only report a value if a source contradicts or updates it.

Structured data (these feed charts, so precision matters more than coverage):
- "metrics": one entry per number a page states, e.g. ARR, MRR, revenue, paying customers, users, headcount. value is the plain number (25000000, not "25M"); unit is the currency code (USD, EUR, TRY, GBP) for money, "%" for growth, otherwise what is counted ("customers", "users", "employees"). period is when the number applies: "2025" for a full-year figure, "2025-Q3" for a quarter, "2025-06" for a monthly figure or a count as of that month. Use the date of the statement if the page gives no other. Never convert currencies, annualise, or compute values. Use metric "revenue_growth" only for a growth rate a page states, with its period. Use "other" with a label for anything else.
- "funding_rounds": rounds a page reports. date as "2025-03-14", "2025-03" or "2025". amount is the plain number in the stated currency, or null if undisclosed. investors as named on the page. Do not list a round you cannot source.
- "events": dated milestones a page reports (launch, partnership, key hire, large customer, founding). Short title, no numbers that the page does not state.
- "risks": material risks for an investor. risk = the risk in one sentence; basis = what it rests on (the fact or observation, with its source in source_urls if any); question = what the scout should ask the founders to confirm or rule it out. A risk without a source is claim_type "ai_interpretation".
- Use "signals" only for positive signals (kind "positive")."""


MARKET_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "competitors", "market_inputs", "unknowns"],
    "properties": {
        "summary": {"type": "string"},
        "competitors": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["name", "website", "description", "difference", "target_customers", "business_model",
                         "pricing", "claim_type", "source_urls"],
            "properties": {
                "name": {"type": "string"}, "website": {"type": "string"}, "description": {"type": "string"},
                "difference": {"type": "string"}, "target_customers": {"type": "string"},
                "business_model": {"type": "string"}, "pricing": {"type": "string"},
                "claim_type": {"type": "string", "enum": CLAIM_TYPES}, "source_urls": _SOURCE_LIST,
            }}},
        "market_inputs": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["input", "value", "description", "currency", "claim_type", "source_urls", "evidence_quote"],
            "properties": {
                "input": {"type": "string", "enum": ["customers", "price"]},
                "value": {"type": "number"}, "description": {"type": "string"}, "currency": {"type": "string"},
                "claim_type": {"type": "string", "enum": CLAIM_TYPES}, "source_urls": _SOURCE_LIST,
                "evidence_quote": {"type": "string"},
            }}},
        "unknowns": {"type": "array", "items": {"type": "string"}},
    },
}

MARKET_SYSTEM = """You help a venture capital scout map a startup's competitors and the inputs for a bottom-up market size.
Use web search, then return JSON matching the schema.

Competitors:
- List up to 8 direct or close competitors (companies selling a similar product to similar customers). Prefer companies active in the same geography, then notable global ones.
- description: one sentence on what the competitor does. difference: one sentence on how the startup differs, or "" if unclear.
- target_customers: who it sells to; business_model: how it charges (e.g. "per-seat subscription"); "" if unclear.
- pricing: only a price stated on a page you read (e.g. "from $49 per user per month, pricing page"); otherwise "".
- Do not state funding, revenue, user or customer numbers for competitors.
- source_urls: pages you actually read that show the competitor and what it does. If you name a competitor from general knowledge without a page, use claim_type "ai_interpretation" and no URLs.

Market inputs (bottom-up: number of potential customers x annual price per customer):
- "customers": how many potential customers exist in the startup's target segment and geography (e.g. registered SMEs in Turkey), with description naming the segment.
- "price": what one customer pays per year for this kind of product (the startup's own pricing page, or comparable products' pricing), with the currency code (USD, EUR, TRY, GBP).
- Only report a number that a page you read states. Never estimate, extrapolate or compute one yourself; if no page states it, leave it out and list it in "unknowns".
- evidence_quote: a short quote (under 25 words) containing the number.

claim_type: "sourced_fact" = independent source (statistics office, industry report, press); "company_reported" = the company's own site; "ai_interpretation" = your own judgement."""


class ProviderError(Exception):
    """A failure with a message that is safe to show the user."""

    def __init__(self, user_message: str, retryable: bool = False):
        super().__init__(user_message)
        self.user_message = redact(user_message)
        self.retryable = retryable


class MissingCredentials(ProviderError):
    pass


@dataclass
class ProviderResult:
    data: dict
    retrieved_urls: set[str] | None = None  # None = provider cannot report what it read
    partial: bool = False
    partial_reason: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    web_searches: int = 0
    model: str | None = None
    extra: dict = field(default_factory=dict)


_KEY_PATTERN = re.compile(r"sk-ant-[A-Za-z0-9_\-]+")


def redact(text: str | None) -> str:
    if not text:
        return ""
    text = _KEY_PATTERN.sub("[redacted]", str(text))
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        secret = os.environ.get(var)
        if secret and len(secret) > 8:
            text = text.replace(secret, "[redacted]")
    return text


MODES = {
    "quick": {"label": "Quick scan", "max_searches": 3, "max_fetches": 0, "effort": "low", "max_tokens": 8000,
              "description": "Up to 3 web searches. Basics: what they do, stage, founders. Usually under a minute."},
    "link": {"label": "Fill from link", "max_searches": 2, "max_fetches": 3, "effort": "low", "max_tokens": 8000,
             "description": "Reads the company website (and up to 2 searches) to fill the basics."},
    "market": {"label": "Competitors & market", "max_searches": 6, "max_fetches": 3, "effort": "medium",
               "max_tokens": 12000,
               "description": "Up to 6 searches. Finds competitors and the customer count and price for market sizing."},
    "deep": {"label": "Deep research", "max_searches": 8, "max_fetches": 4, "effort": "high", "max_tokens": 16000,
             "description": "Up to 8 searches and 4 page reads. Funding, traction, team background, risks. A few minutes."},
}

# Claude Opus 5.5 list prices (USD per token) and web search ($10 / 1,000 searches).
PRICE_IN, PRICE_OUT, PRICE_SEARCH = 4 / 1e6, 20 / 1e6, 10 / 1000


def estimate_cost(input_tokens: int, output_tokens: int, searches: int) -> float:
    return input_tokens * PRICE_IN + output_tokens * PRICE_OUT + searches * PRICE_SEARCH


def estimate_bounds(mode: str) -> tuple[float, float]:
    m = MODES[mode]
    low = estimate_cost(8_000, 1_500, 1)
    high = estimate_cost({"deep": 90_000, "market": 60_000}.get(mode, 30_000), m["max_tokens"] // 2, m["max_searches"])
    return low, high


def estimate_range(mode: str, count: int = 1) -> str:
    low, high = estimate_bounds(mode)
    return f"≈ ${low * count:.2f}–${high * count:.2f}"


MEMO_SYSTEM = """You write short investment memos for a venture capital scout, using ONLY the facts provided.

Rules:
- Use exactly these sections as Markdown "## " headings: What does the company do?, Why now?, Market, Competition,
  Traction, Why this team?, Evidence for the opportunity, Key risks and open questions, Recommended next step.
- Market: present the computed TAM/SAM/SOM as the scout's bottom-up estimate, state the formula and which inputs are assumptions. Do not compute new figures.
- Competition: name the recorded competitors and how the company differs. If none are recorded, say so.
- Traction: use only the recorded data points and the computed growth figures.
- Every "conflict" from the consistency checks must appear under Key risks and open questions.
- Every factual sentence must end with the bracketed source number(s) given with that fact, e.g. [2]. Facts without a number are the scout's own notes: attribute them ("per the scout's notes").
- Keep the labels: say "the company reports" for company-reported facts; mark interpretations as such.
- Never add numbers, names, dates, investors, customers or credentials that are not in the facts. If a section has no supporting facts, write "Insufficient evidence." and list what is missing.
- Be concise: about 400-650 words. Write in English. No preamble, no title line, no closing remarks.
- Write like an analyst's note to partners: plain, direct sentences of varied length, first person where natural.
  No ✔, ✘, emojis, em dashes or semicolons, no slogans, and none of these stock phrases: compelling, robust,
  seamless, cutting-edge, game-changer, well-positioned, poised to, landscape, leverage, unlock, tailwinds,
  it's worth noting, a testament to, navigate, delve."""

MEMO_MAX_TOKENS = 6000


def estimate_memo_cost() -> str:
    return f"≈ ${estimate_cost(3_000, 1_000, 0):.2f}–${estimate_cost(8_000, MEMO_MAX_TOKENS, 0):.2f}"


def _env_credentials() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str | None = None, client=None, api_key: str | None = None):
        self.progress = None  # optional callable(str): set by research.start_research to report real stages
        self.model = model or os.environ.get("SCOUTAI_MODEL", DEFAULT_MODEL)
        self._client = client  # injected in tests
        self._api_key = api_key or None  # per-session key; never stored or logged

    def available(self) -> tuple[bool, str]:
        if self._client is not None:
            return True, "ok"
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False, "The `anthropic` package is not installed. Run `pip install -r requirements.txt`."
        if not self._api_key and not _env_credentials():
            return False, ("No Anthropic API key found. Set ANTHROPIC_API_KEY in your environment or in a `.env` "
                           "file next to app.py, then restart ScoutAI. Everything else works without it.")
        return True, "ok"

    def _client_or_raise(self):
        if self._client is not None:
            return self._client
        ok, reason = self.available()
        if not ok:
            raise MissingCredentials(reason)
        import anthropic
        if self._api_key:
            return anthropic.Anthropic(api_key=self._api_key, max_retries=2, timeout=300)
        return anthropic.Anthropic(max_retries=2, timeout=300)

    def research(self, prompt: str, mode: str) -> ProviderResult:
        import anthropic

        cfg = MODES[mode]
        client = self._client_or_raise()
        tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": cfg["max_searches"]}]
        if cfg["max_fetches"]:
            tools.append({"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": cfg["max_fetches"]})
        messages = [{"role": "user", "content": prompt}]
        use_fallbacks = os.environ.get("SCOUTAI_FALLBACKS", "1") != "0"
        totals = {"in": 0, "out": 0, "search": 0}
        retrieved: set[str] = set()
        response = None

        def call():
            system, schema = (MARKET_SYSTEM, MARKET_SCHEMA) if mode == "market" else (SYSTEM_PROMPT, OUTPUT_SCHEMA)
            kwargs = dict(model=self.model, max_tokens=cfg["max_tokens"], system=system, tools=tools,
                          messages=messages,
                          output_config={"effort": cfg["effort"],
                                         "format": {"type": "json_schema", "schema": schema}})
            if use_fallbacks:
                return client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                                   fallbacks="default", **kwargs)
            return client.messages.create(**kwargs)

        try:
            for _ in range(4):  # first call + up to 3 pause_turn continuations
                try:
                    response = call()
                except anthropic.BadRequestError as e:
                    if use_fallbacks and "fallback" in str(e).lower():
                        use_fallbacks = False
                        response = call()
                    else:
                        raise
                usage = response.usage
                totals["in"] += getattr(usage, "input_tokens", 0) or 0
                totals["out"] += getattr(usage, "output_tokens", 0) or 0
                stu = getattr(usage, "server_tool_use", None)
                totals["search"] += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0
                retrieved |= _collect_urls(response.content)
                if self.progress:
                    self.progress(f"{totals['search']} web search{'es' if totals['search'] != 1 else ''} run, "
                                  f"{len(retrieved)} page{'s' if len(retrieved) != 1 else ''} retrieved so far")
                if response.stop_reason != "pause_turn":
                    break
                messages = [messages[0], {"role": "assistant", "content": response.content}]
        except anthropic.AuthenticationError:
            raise MissingCredentials("The Anthropic API key was rejected. Check the key and try again.")
        except anthropic.PermissionDeniedError:
            raise ProviderError("The API key does not have access to this model or to web search.")
        except anthropic.RateLimitError:
            raise ProviderError("Rate limited by the Anthropic API. Wait a minute and try again.", retryable=True)
        except anthropic.BadRequestError as e:
            raise ProviderError(f"The research request was rejected: {getattr(e, 'message', e)}")
        except anthropic.APIStatusError as e:
            raise ProviderError(f"Anthropic API error ({e.status_code}). Try again later.", retryable=True)
        except anthropic.APIConnectionError:
            raise ProviderError("Could not reach the Anthropic API. Check your internet connection.", retryable=True)

        result_kw = dict(retrieved_urls=retrieved, input_tokens=totals["in"], output_tokens=totals["out"],
                         web_searches=totals["search"], model=getattr(response, "model", self.model))
        if response.stop_reason == "refusal":
            raise ProviderError("The model declined this research request.")
        text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text")
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            if response.stop_reason in ("max_tokens", "pause_turn"):
                raise ProviderError("Research stopped before finishing (output limit). Nothing was saved; "
                                    "try a quick scan or run again.", retryable=True)
            raise ProviderError("The research result could not be read. Nothing was saved.")
        partial = response.stop_reason in ("max_tokens", "pause_turn")
        return ProviderResult(data=data, partial=partial,
                              partial_reason="Search limit reached before the model finished." if partial else None,
                              **result_kw)

    def write_memo(self, prompt: str, system: str | None = None) -> ProviderResult:
        return _memo_call(self, prompt, system)


def _memo_call(provider, prompt: str, system: str | None = None) -> ProviderResult:
    import anthropic

    client = provider._client_or_raise()
    try:
        response = client.messages.create(
            model=provider.model, max_tokens=MEMO_MAX_TOKENS, system=system or MEMO_SYSTEM,
            messages=[{"role": "user", "content": prompt}], output_config={"effort": "medium"})
    except anthropic.AuthenticationError:
        raise MissingCredentials("The Anthropic API key was rejected. Check the key and try again.")
    except anthropic.RateLimitError:
        raise ProviderError("Rate limited by the Anthropic API. Wait a minute and try again.", retryable=True)
    except anthropic.APIStatusError as e:
        raise ProviderError(f"Anthropic API error ({e.status_code}). Try again later.", retryable=True)
    except anthropic.APIConnectionError:
        raise ProviderError("Could not reach the Anthropic API. Check your internet connection.", retryable=True)
    if response.stop_reason == "refusal":
        raise ProviderError("The model declined to write this memo.")
    text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text").strip()
    if not text:
        raise ProviderError("The model returned an empty memo. Nothing was saved.")
    usage = response.usage
    return ProviderResult(data={"memo": text}, partial=response.stop_reason == "max_tokens",
                          partial_reason="The memo was cut off at the length limit." if response.stop_reason == "max_tokens" else None,
                          input_tokens=getattr(usage, "input_tokens", 0) or 0,
                          output_tokens=getattr(usage, "output_tokens", 0) or 0,
                          model=getattr(response, "model", provider.model))



def _collect_urls(content) -> set[str]:
    urls = set()
    for block in content or []:
        btype = getattr(block, "type", None)
        inner = getattr(block, "content", None)
        if btype == "web_search_tool_result" and isinstance(inner, list):
            for item in inner:
                url = getattr(item, "url", None) or (item.get("url") if isinstance(item, dict) else None)
                if url:
                    urls.add(url)
        elif btype == "web_fetch_tool_result" and inner is not None:
            url = getattr(inner, "url", None) or (inner.get("url") if isinstance(inner, dict) else None)
            if url:
                urls.add(url)
        elif btype == "text":
            for c in getattr(block, "citations", None) or []:
                url = getattr(c, "url", None)
                if url:
                    urls.add(url)
    return urls


class DemoProvider:
    """Offline provider for trying the review flow without an API key.

    Enabled only with SCOUTAI_DEMO_PROVIDER=1. It never touches the network and
    labels everything it returns as demo data.
    """
    name = "demo"
    model = "offline-demo"

    def available(self) -> tuple[bool, str]:
        return True, "ok"

    def research(self, prompt: str, mode: str) -> ProviderResult:
        url = "https://example.com/demo-source"
        if mode == "market":
            return ProviderResult(
                data={
                    "summary": "DEMO DATA – generated offline to show the review flow. Not real research.",
                    "competitors": [
                        {"name": "Demo Rival One", "website": "https://example.com/rival-one",
                         "description": "Sells a similar product to the same customers (demo).",
                         "difference": "Focuses on larger companies (demo).", "target_customers": "Enterprises (demo)",
                         "business_model": "Annual licence (demo)", "pricing": "From $99 a month (demo)",
                         "claim_type": "company_reported", "source_urls": [url]},
                        {"name": "Demo Rival Two", "website": "", "description": "Named without a source (demo).",
                         "difference": "", "target_customers": "", "business_model": "", "pricing": "$10 (unsourced)",
                         "claim_type": "ai_interpretation", "source_urls": []},
                    ],
                    "market_inputs": [
                        {"input": "customers", "value": 120000, "description": "Demo segment size",
                         "currency": "", "claim_type": "sourced_fact", "source_urls": [url],
                         "evidence_quote": "demo: 120,000 businesses"},
                        {"input": "price", "value": 900, "description": "Unsourced demo price (should be dropped)",
                         "currency": "USD", "claim_type": "ai_interpretation", "source_urls": [],
                         "evidence_quote": ""},
                    ],
                    "unknowns": ["annual price per customer"],
                },
                retrieved_urls={url}, web_searches=0, model=self.model)
        return ProviderResult(
            data={
                "summary": "DEMO DATA – generated offline to show the review flow. Not real research.",
                "fields": [
                    {"field": "business_model", "value": "B2B SaaS (demo)", "claim_type": "ai_interpretation",
                     "source_urls": [], "evidence_quote": ""},
                    {"field": "product", "value": "Demo product description from the company site.",
                     "claim_type": "company_reported", "source_urls": [url], "evidence_quote": "demo quote"},
                    {"field": "total_raised", "value": "$9M (unsourced, should be dropped)",
                     "claim_type": "sourced_fact", "source_urls": [], "evidence_quote": ""},
                ],
                "founders": [], "signals": [
                    {"kind": "positive", "text": "Demo signal: pilot customers named on the company site.",
                     "claim_type": "company_reported", "source_urls": [url]}],
                "metrics": [
                    {"metric": "arr", "label": "", "value": 1200000, "unit": "USD", "period": "2026-06",
                     "claim_type": "company_reported", "source_urls": [url], "evidence_quote": "demo: $1.2M ARR"},
                    {"metric": "arr", "label": "", "value": 700000, "unit": "USD", "period": "2025-12",
                     "claim_type": "company_reported", "source_urls": [url], "evidence_quote": "demo: $700K ARR"},
                    {"metric": "revenue", "label": "", "value": 5000000, "unit": "USD", "period": "2026",
                     "claim_type": "ai_interpretation", "source_urls": [], "evidence_quote": ""},
                ],
                "funding_rounds": [
                    {"round": "Seed", "date": "2025-04", "amount": 3000000, "currency": "USD",
                     "investors": ["Demo Ventures"], "claim_type": "sourced_fact", "source_urls": [url],
                     "evidence_quote": "demo: raised $3M seed"},
                    {"round": "Pre-seed", "date": "2024", "amount": None, "currency": "", "investors": [],
                     "claim_type": "company_reported", "source_urls": [url], "evidence_quote": ""},
                ],
                "events": [
                    {"date": "2025-09", "title": "Public launch (demo)", "kind": "product",
                     "claim_type": "company_reported", "source_urls": [url]},
                ],
                "risks": [
                    {"risk": "Demo risk: crowded category.", "basis": "Several similar products exist (demo).",
                     "question": "What do customers switch from, and why?", "claim_type": "ai_interpretation",
                     "source_urls": []}],
                "unknowns": ["revenue", "customers"],
                "open_questions": ["Who are the paying customers today?"],
            },
            retrieved_urls={url}, web_searches=0, model=self.model)


    def write_memo(self, prompt: str, system: str | None = None) -> ProviderResult:
        if system and system.startswith("You are a skeptical partner"):
            return ProviderResult(data={"memo": DEMO_IC}, model=self.model)
        if system and "VERDICT:" in system:
            return ProviderResult(data={"memo": DEMO_CASE_STUDY}, model=self.model)
        memo = """## What does the company do?
DEMO MEMO - generated offline, not real analysis. The company reports a demo product [1].

## Why now?
Insufficient evidence.

## Market
Insufficient evidence.

## Competition
Insufficient evidence.

## Traction
Insufficient evidence.

## Why this team?
Insufficient evidence.

## Evidence for the opportunity
Claims 4,200 users [1].

## Key risks and open questions
- Who pays?

## Recommended next step
Complete basic research."""
        return ProviderResult(data={"memo": memo}, model=self.model)


DEMO_CASE_STUDY = """## Summary
- DEMO MEMO, generated offline and not real analysis. The company reports a demo product [1].
  - Deal terms not entered yet
## Recommendation
- **Take a first meeting before deciding anything.**
- Why I like it:
  - The company reports early users [1].
- What worries me:
  - There is no independent evidence of traction yet.
VERDICT: Market | orange | Not enough evidence yet
- No market sizing in the record.
VERDICT: Traction | orange | Early, and only company-reported
- The company claims 4,200 users [1].
VERDICT: Product and margins | orange | Not enough evidence yet
- No pricing or cost data recorded.
VERDICT: Team | orange | Not enough evidence yet
- No founders recorded.
VERDICT: Strategic fit | green | A group business could pilot it
- See the corporate fit lines.
VERDICT: Next steps for the company | orange | Not enough evidence yet
- Ask for the 18-month plan.
## Exit
VERDICT: Comparables | gray | Not assessed in demo mode
- Demo only.
VERDICT: Timing | gray | Not assessed in demo mode
- Demo only.
VERDICT: Possible acquirers | gray | Not assessed in demo mode
- Demo only."""

DEMO_IC = """Q: DEMO - What do customers switch from, and why now?
A: Not in the record yet: ask for three customer references.
Q: Is the valuation supported by traction?
A: Deal terms not entered yet.
Q: Which group business would pilot it first?
A: See the corporate fit result.
Q: What does the team lack?
A: Not in the record yet: no founders recorded.
Q: Who buys this company in 7 years?
A: Not in the record yet: map acquirers in diligence."""


def public_demo() -> bool:
    """A shared, public deployment: fictional data, and AI runs offline unless a session unlocks it."""
    return os.environ.get("SCOUTAI_PUBLIC_DEMO") == "1"


def default_provider(api_key: str | None = None):
    """Pick the provider. In a public deployment the server's own key is never used implicitly:
    real research needs a key handed in for this session (the visitor's own, or the owner's
    after the access code was entered). Without one, the offline demo provider is used."""
    if os.environ.get("SCOUTAI_DEMO_PROVIDER") == "1":
        return DemoProvider()
    if public_demo():
        return AnthropicProvider(api_key=api_key) if api_key else DemoProvider()
    return AnthropicProvider(api_key=api_key)
