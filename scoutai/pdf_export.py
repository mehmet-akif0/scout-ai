"""Generate a PDF from a Markdown investment memo."""
from __future__ import annotations

import re
import unicodedata
from io import BytesIO

from fpdf import FPDF


_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"\*(.+?)\*")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_COLOUR_TAG = re.compile(r":(?:red|green|blue|orange|violet|gray|grey)\[([^\]]*)\]")
_BADGE = re.compile(r":(?:\w+-)?badge\[([^\]]*)\]")
_MATERIAL = re.compile(r":material/\w+:")


def _strip_md(text: str) -> str:
    text = _COLOUR_TAG.sub(r"\1", text)
    text = _BADGE.sub(r"[\1]", text)
    text = _MATERIAL.sub("", text)
    text = _LINK.sub(r"\1", text)
    return text.strip()


def _latin1_safe(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    replacements = {
        "\u2013": "-", "\u2014": "--", "\u2018": "'", "\u2019": "'",
        "\u201c": '"', "\u201d": '"', "\u2026": "...", "\u2022": "-",
        "\u2032": "'", "\u2033": '"', "\u00a0": " ", "\u200b": "",
        "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2015": "--",
        "\u2192": "->", "\u2190": "<-", "\u2264": "<=", "\u2265": ">=",
        "\u2248": "~", "\u2260": "!=", "\u00d7": "x", "\u00f7": "/",
        "\u20ac": "EUR", "\u00a3": "GBP", "\u00a5": "JPY",
        "\u2122": "(TM)", "\u00ae": "(R)", "\u00a9": "(c)",
        "\u2713": "[x]", "\u2717": "[ ]", "\u2714": "[x]", "\u2716": "[ ]",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _mc(pdf: FPDF, w: int, h: int, text: str) -> None:
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(w, h, text, new_x="LMARGIN", new_y="NEXT")


def memo_to_pdf(markdown: str, company_name: str = "Company") -> bytes:
    pdf = FPDF()
    pdf.set_margins(20, 20, 20)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(50, 50, 80)
    pdf.cell(0, 12, _latin1_safe(company_name), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(0, 6, "Investment Memo", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    pdf.set_draw_color(130, 140, 248)
    pdf.set_line_width(0.6)
    pdf.line(20, pdf.get_y(), 190, pdf.get_y())
    pdf.ln(8)

    for line in markdown.split("\n"):
        stripped = line.strip()
        if not stripped:
            pdf.ln(3)
            continue

        if stripped.startswith("# "):
            pdf.ln(4)
            pdf.set_font("Helvetica", "B", 16)
            pdf.set_text_color(50, 50, 80)
            _mc(pdf, 0, 8, _latin1_safe(_strip_md(stripped[2:])))
            pdf.ln(2)
        elif stripped.startswith("## "):
            pdf.ln(4)
            pdf.set_font("Helvetica", "B", 13)
            pdf.set_text_color(70, 70, 100)
            _mc(pdf, 0, 7, _latin1_safe(_strip_md(stripped[3:])))
            pdf.ln(2)
        elif stripped.startswith("### "):
            pdf.ln(3)
            pdf.set_font("Helvetica", "B", 11)
            pdf.set_text_color(80, 80, 110)
            _mc(pdf, 0, 6, _latin1_safe(_strip_md(stripped[4:])))
            pdf.ln(1)
        elif stripped.startswith("- ") or stripped.startswith("* "):
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(40, 40, 40)
            bullet_text = _latin1_safe(_strip_md(stripped[2:]))
            _mc(pdf, 0, 5, "  - " + bullet_text)
        elif stripped.startswith("---"):
            pdf.ln(2)
            pdf.set_draw_color(200, 200, 200)
            pdf.set_line_width(0.3)
            pdf.line(20, pdf.get_y(), 190, pdf.get_y())
            pdf.ln(4)
        else:
            pdf.set_font("Helvetica", "", 10)
            pdf.set_text_color(40, 40, 40)
            text = _strip_md(stripped)
            text = _BOLD.sub(r"\1", text)
            text = _ITALIC.sub(r"\1", text)
            _mc(pdf, 0, 5, _latin1_safe(text))

    buf = BytesIO()
    pdf.output(buf)
    return buf.getvalue()
