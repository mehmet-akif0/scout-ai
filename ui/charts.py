"""Plotly charts for the profile dashboard. Each one is drawn only from recorded, validated data.

Design rules: one accent (forest green) for the company's own series; evidence types keep the same
colours everywhere (sourced = blue, company-reported = brass, AI = violet, scout's own = grey);
every point's hover shows value with unit, period, evidence type and source.
"""
from __future__ import annotations

from datetime import date

import plotly.graph_objects as go

from scoutai import funding, market, repo, traction
from scoutai.intel import fmt_value, period_label

INK, MUTED, LINE, ACCENT = "#14201A", "#6E6A60", "#E2D9C8", "#0F5A44"
CLAIM_COLOR = {"sourced_fact": "#2D5F8A", "company_reported": "#B7862B", "ai_interpretation": "#6A4C93",
               "user_note": "#6E6A60", None: "#6E6A60"}
CLAIM_NAME = {"sourced_fact": "Sourced fact", "company_reported": "Company-reported",
              "ai_interpretation": "AI interpretation", "user_note": "Your entry", None: "Unlabelled"}
FONT = "Schibsted Grotesk, Helvetica, Arial, sans-serif"
CONFIG = {"displayModeBar": False, "responsive": True}


def _layout(fig: go.Figure, height: int, legend: bool = False) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)", font=dict(family=FONT, color=INK, size=12), showlegend=legend,
        legend=dict(orientation="h", y=-0.22, x=0, font=dict(size=11, color=MUTED)),
        hoverlabel=dict(bgcolor="#FFFDF8", bordercolor=LINE, font=dict(family=FONT, color=INK, size=12)))
    fig.update_xaxes(showgrid=False, linecolor=LINE, tickfont=dict(color=MUTED), ticks="outside", tickcolor=LINE)
    fig.update_yaxes(gridcolor="#EFE8DA", zeroline=False, tickfont=dict(color=MUTED))
    return fig


def _period_date(period: str) -> date:
    g = traction.granularity(period)
    if g == "year":
        return date(int(period), 7, 1)  # mid-year, so annual bars sit over their year
    if g == "quarter":
        y, q = period.split("-Q")
        return date(int(y), (int(q) - 1) * 3 + 2, 15)
    y, m = period.split("-")
    return date(int(y), int(m), 1)


def _src(url: str | None) -> str:
    return repo.domain_of(url) or "no link" if url else "no link"


def traction_chart(name: str, sm: dict) -> go.Figure:
    """One metric over time, comparable points only. Markers are coloured by evidence type; missing
    periods stay empty (the line is not filled in)."""
    pts = sm["series"]
    unit = pts[-1].get("unit") or next((p.get("unit") for p in pts if p.get("unit")), "")
    g = sm["granularity"]
    fig = go.Figure()
    x = [_period_date(p["period"]) for p in pts]
    if g == "month":
        fig.add_trace(go.Scatter(x=x, y=[p["value"] for p in pts], mode="lines", hoverinfo="skip",
                                 line=dict(color=ACCENT, width=2.4), showlegend=False))
    else:
        fig.add_trace(go.Bar(x=x, y=[p["value"] for p in pts], hoverinfo="skip", showlegend=False,
                             marker=dict(color="rgba(15,90,68,.16)", line=dict(color=ACCENT, width=1.2)),
                             width=[1000 * 3600 * 24 * (250 if g == "year" else 60)] * len(pts)))
    for claim in dict.fromkeys(p.get("claim_type") for p in pts):
        sub = [p for p in pts if p.get("claim_type") == claim]
        fig.add_trace(go.Scatter(
            x=[_period_date(p["period"]) for p in sub], y=[p["value"] for p in sub], mode="markers",
            name=CLAIM_NAME.get(claim, claim), marker=dict(size=9, color=CLAIM_COLOR.get(claim, MUTED),
                                                           line=dict(color="#FFFDF8", width=1.5)),
            customdata=[[period_label(p["period"]), fmt_value(p["value"], p.get("unit") or unit),
                         CLAIM_NAME.get(claim, claim), _src(p.get("source_url"))] for p in sub],
            hovertemplate=f"<b>{name}</b><br>%{{customdata[0]}}: <b>%{{customdata[1]}}</b><br>"
                          "%{customdata[2]} · source: %{customdata[3]}<extra></extra>"))
    _layout(fig, 230, legend=len({p.get("claim_type") for p in pts}) > 1)
    fig.update_yaxes(title=dict(text=unit or None, font=dict(size=11, color=MUTED)), rangemode="tozero")
    fig.update_xaxes(tickformat="%Y" if g == "year" else "%b %Y")
    return fig


LANES = ["Company", "Product", "Customers", "Partnership", "Team", "Funding", "Other"]


def timeline_chart(items: list[dict]) -> go.Figure:
    """Dated milestones on one time axis, one lane per kind. Year-only dates are placed mid-year and
    marked as approximate in the hover."""
    lanes = [lane for lane in LANES if any(i["lane"] == lane for i in items)]
    fig = go.Figure()
    for claim in dict.fromkeys(i.get("claim") for i in items):
        sub = [i for i in items if i.get("claim") == claim]
        xs = []
        for i in sub:
            d = i["date"]
            xs.append(date(int(d[:4]), 7, 1) if len(d) == 4 else date(int(d[:4]), int(d[5:7]), int(d[8:10]) if len(d) == 10 else 15))
        fig.add_trace(go.Scatter(
            x=xs, y=[i["lane"] for i in sub], mode="markers+text", name=CLAIM_NAME.get(claim, claim),
            text=[i["title"] if len(i["title"]) < 34 else i["title"][:32] + "…" for i in sub],
            textposition="top center", textfont=dict(size=11, color=INK),
            marker=dict(size=12, symbol="diamond", color=CLAIM_COLOR.get(claim, MUTED),
                        line=dict(color="#FFFDF8", width=1.5)),
            customdata=[[i["title"], i["date"] + (" (year only)" if len(i["date"]) == 4 else ""),
                         CLAIM_NAME.get(claim, claim), _src(i.get("source"))] for i in sub],
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>%{customdata[2]} · source: "
                          "%{customdata[3]}<extra></extra>"))
    _layout(fig, 90 + 58 * len(lanes), legend=len({i.get("claim") for i in items}) > 1)
    fig.update_yaxes(categoryorder="array", categoryarray=list(reversed(lanes)), gridcolor="#F1EBDF")
    fig.update_xaxes(showgrid=True, gridcolor="#F4EFE5")
    if items:
        first, last = min(funding.date_sort_value(i["date"]) for i in items), max(
            funding.date_sort_value(i["date"]) for i in items)
        fig.update_xaxes(range=[f"{int(first[:4]) - 1}-07-01", f"{int(last[:4]) + 1}-06-30"])
    return fig


def rounds_chart(rounds: list[dict], currency: str) -> go.Figure:
    """Disclosed round amounts in one currency. Undisclosed rounds are not drawn (they are not zero)."""
    rows = [r for r in rounds if r.get("amount") is not None and r.get("currency") == currency]
    fig = go.Figure(go.Bar(
        x=[f"{r['round']}<br><span style='font-size:10px'>{r.get('announced') or 'date unknown'}</span>" for r in rows],
        y=[r["amount"] for r in rows], text=[market.fmt_money(r["amount"], currency) for r in rows],
        textposition="outside", cliponaxis=False,
        marker=dict(color=[CLAIM_COLOR.get(r.get("claim_type"), MUTED) for r in rows]),
        customdata=[[r["round"], market.fmt_money(r["amount"], currency), r.get("announced") or "date unknown",
                     r.get("investors") or "investors not recorded", CLAIM_NAME.get(r.get("claim_type")),
                     _src(r.get("source_url"))] for r in rows],
        hovertemplate="<b>%{customdata[0]}</b> · %{customdata[1]}<br>%{customdata[2]}<br>%{customdata[3]}<br>"
                      "%{customdata[4]} · source: %{customdata[5]}<extra></extra>"))
    _layout(fig, 250)
    fig.update_yaxes(title=dict(text=currency, font=dict(size=11, color=MUTED)), rangemode="tozero")
    return fig


def market_chart(size: dict) -> go.Figure:
    """TAM ⊃ SAM ⊃ SOM as nested bars on one scale (not a pie: they are subsets, not shares)."""
    cur = size["currency"]
    rows = [(k.upper(), size[k]) for k in ("tam", "sam", "som") if size.get(k) is not None]
    tam = size.get("tam") or 1
    fig = go.Figure(go.Bar(
        y=[r[0] for r in rows], x=[r[1] for r in rows], orientation="h",
        marker=dict(color=["rgba(15,90,68,.22)", "rgba(15,90,68,.55)", ACCENT][: len(rows)],
                    line=dict(color=ACCENT, width=1)),
        text=[f"{market.fmt_money(v, cur)}" + ("" if k == "TAM" else f"  ·  {v / tam * 100:.2g}% of TAM")
              for k, v in rows],
        textposition="outside", cliponaxis=False,
        customdata=[{"TAM": "customers × annual price", "SAM": "TAM × serviceable share (your assumption)",
                     "SOM": "SAM × obtainable share (your assumption)"}[k] for k, _ in rows],
        hovertemplate="<b>%{y}</b>: %{x:,.0f} " + cur + "<br>%{customdata}<extra></extra>"))
    _layout(fig, 70 + 44 * len(rows))
    fig.update_yaxes(categoryorder="array", categoryarray=[r[0] for r in reversed(rows)], showgrid=False)
    fig.update_xaxes(showgrid=True, gridcolor="#EFE8DA", range=[0, tam * 1.35], tickformat="~s")
    return fig
