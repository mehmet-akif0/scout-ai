"""A brief or memo as a PDF that reads like a memo a person wrote.

Plain black serif type, a To / From / Date / Re block, thin rules under section titles and
nothing else: no coloured bands, badges or icons. Verdict colours used on screen are dropped;
a verdict line becomes "Market. Growing, but early" with the verdict in italics.
"""
from __future__ import annotations

import io
import re
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.fonts import addMapping
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import templates

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
INK, MID = colors.HexColor("#111111"), colors.HexColor("#555555")
_FONT = None


def _font() -> str:
    """Liberation Serif (bundled, SIL OFL) so Turkish and other accented letters print; Times as a fallback."""
    global _FONT
    if _FONT:
        return _FONT
    files = {"Memo": "Regular", "Memo-B": "Bold", "Memo-I": "Italic", "Memo-BI": "BoldItalic"}
    try:
        for name, style in files.items():
            pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / f"LiberationSerif-{style}.ttf")))
        addMapping("Memo", 0, 0, "Memo"), addMapping("Memo", 1, 0, "Memo-B")
        addMapping("Memo", 0, 1, "Memo-I"), addMapping("Memo", 1, 1, "Memo-BI")
        _FONT = "Memo"
    except Exception:  # fonts missing: fall back to a built-in serif (no Turkish-specific letters)
        _FONT = "Times-Roman"
    return _FONT


def _styles():
    f = _font()
    bold = "Memo-B" if f == "Memo" else "Times-Bold"
    ital = "Memo-I" if f == "Memo" else "Times-Italic"
    base = ParagraphStyle("body", fontName=f, fontSize=11, leading=14.5, textColor=INK)
    return {
        "label": ParagraphStyle("label", fontName=bold, fontSize=10, leading=13, textColor=MID),
        "meta": ParagraphStyle("meta", parent=base, fontSize=10.5, leading=14),
        "h1": ParagraphStyle("h1", parent=base, fontName=bold, fontSize=12, leading=15, spaceBefore=14, spaceAfter=2),
        "h2": ParagraphStyle("h2", parent=base, fontName=bold, fontSize=11, leading=14, spaceBefore=9, spaceAfter=3),
        "body": ParagraphStyle("p", parent=base, spaceAfter=5),
        "quote": ParagraphStyle("q", parent=base, fontName=ital, fontSize=10, leading=13.5, leftIndent=12,
                                textColor=MID, spaceAfter=5),
        "small": ParagraphStyle("small", parent=base, fontSize=9, leading=12, textColor=MID, spaceAfter=2),
        "italic": ital,
    }


_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_BARE = re.compile(r"(?<![\"'>=])(https?://[^\s<)]+)")


def _inline(text: str) -> str:
    """Markdown inline marks to ReportLab markup."""
    links: list[str] = []

    def keep(markup: str) -> str:
        links.append(markup)
        return f"\x00{len(links) - 1}\x00"

    text = _LINK.sub(lambda m: keep(f'<link href="{escape(m.group(2))}"><u>{escape(m.group(1))}</u></link>'), text)
    text = _BARE.sub(lambda m: keep(f'<link href="{escape(m.group(1))}">{escape(m.group(1))}</link>'), text)
    text = escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", text)
    text = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"<i>\1</i>", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: links[int(m.group(1))], text)


def _clean_title(title: str) -> str:
    title = re.sub(r"^VC Case Study\s*[–-]\s*", "", title.strip())
    return title.replace(" — ", ": ")


def build_pdf(markdown: str, company: str = "", fund: str = "", author: str = "",
              on: date | None = None) -> bytes:
    """The brief as PDF bytes. `fund` and `author` fill the To and From lines when known."""
    st = _styles()
    lines = templates.plain(markdown or "").splitlines()
    title = next((ln[2:].strip() for ln in lines if ln.startswith("# ")), "") or f"{company} investment memo"
    story: list = [Paragraph("MEMORANDUM", st["label"]), Spacer(1, 6)]
    rows = [("To:", f"{fund} Investment Committee" if fund else "Investment Committee")]
    if author:
        rows.append(("From:", author))
    day = on or date.today()
    rows += [("Date:", f"{day:%B} {day.day}, {day.year}"), ("Re:", _clean_title(title))]
    head = Table([[Paragraph(f"<b>{a}</b>", st["meta"]), Paragraph(_inline(b), st["meta"])] for a, b in rows],
                 colWidths=[18 * mm, 148 * mm])
    head.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [head, Spacer(1, 8), HRFlowable(width="100%", thickness=0.8, color=INK), Spacer(1, 2)]

    group: list = []
    in_sources = False
    after_title = False

    def flush():
        nonlocal group
        if group:
            story.append(KeepTogether(group))
            group = []

    def add(flowable):
        (group if group else story).append(flowable)

    def heading(flowable, rule: bool):
        nonlocal group
        # A section title stays with its first block; a subsection directly under a title joins it.
        if not (group and getattr(group[-1], "_memo_rule", False)):
            flush()
        group.append(flowable)
        if rule:
            hr = HRFlowable(width="100%", thickness=0.4, color=MID, spaceAfter=5)
            hr._memo_rule = True
            group.append(hr)

    for raw in lines:
        ln = raw.rstrip()
        if not ln.strip():
            continue
        if ln.startswith("# "):
            after_title = True
            continue
        if after_title and re.fullmatch(r"_.+_\s*", ln.strip()):
            after_title = False  # the drafting note under the title is for the screen, not the reader
            continue
        after_title = False
        if m := re.match(r"^#{2,}\s+(.*)$", ln):
            text = m.group(1).strip()
            in_sources = text.lower().rstrip(":") == "sources"
            level = len(ln) - len(ln.lstrip("#"))
            heading(Paragraph(_inline(text), st["h1" if level == 2 else "h2"]), rule=level == 2)
            continue
        if re.fullmatch(r"\s*(-{3,}|\*{3,}|_{3,})\s*", ln):
            flush()
            story.append(HRFlowable(width="100%", thickness=0.4, color=MID, spaceBefore=4, spaceAfter=4))
            continue
        if m := re.match(r"^\*\*(.+?):\*\*\s*\*\*(.+?)\*\*\s*$", ln.strip()):
            heading(Paragraph(f"{_inline(m.group(1))}. <font name='{st['italic']}'>{_inline(m.group(2))}</font>",
                              st["h2"]), rule=False)
            continue
        if m := re.fullmatch(r"\*\*([^*]{1,60}?)\*\*", ln.strip()):
            if not m.group(1).rstrip().endswith((".", ":", "!", "?")):
                heading(Paragraph(_inline(m.group(1)), st["h2"]), rule=False)
                continue
        if ln.lstrip().startswith(">"):
            add(Paragraph(_inline(re.sub(r"^\s*>\s?", "", ln)), st["quote"]))
            continue
        if ln.startswith("Sources:"):
            flush()
            story += [Spacer(1, 10), Paragraph("<b>Sources:</b> " + _inline(ln[8:].strip()), st["small"])]
            continue
        if m := re.match(r"^(\s*)(?:[-*+]|(\d+)[.)])\s+(.*)$", ln):
            level = len(m.group(1).replace("\t", "  ")) // 2
            mark = f"{m.group(2)}." if m.group(2) else ("–" if level == 0 else "·")
            base = st["small"] if in_sources else st["body"]
            style = ParagraphStyle(f"li{level}{in_sources}", parent=base, leftIndent=4 + level * 16 + 13,
                                   firstLineIndent=-13, spaceAfter=2 if in_sources else 3)
            add(Paragraph(f"{mark}&nbsp;&nbsp;{_inline(m.group(3))}", style))
            continue
        add(Paragraph(_inline(ln.strip()), st["small"] if in_sources else st["body"]))
    flush()

    font = _font()
    running = _clean_title(title)

    def page(c, d):
        c.saveState()
        c.setFont(font, 9)
        c.setFillColor(MID)
        c.drawCentredString(A4[0] / 2, 12 * mm, str(d.page))
        if d.page > 1:
            c.drawString(22 * mm, A4[1] - 12 * mm, running[:90])
            c.drawRightString(A4[0] - 22 * mm, A4[1] - 12 * mm, "Confidential")
        c.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=20 * mm,
                            bottomMargin=20 * mm, title=running, author=author or "")
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()
