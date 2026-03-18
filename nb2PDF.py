#!/usr/bin/env python3
"""
nb2pdf_agent.py — Jupyter Notebook to Professional PDF Agent
Converts any .ipynb file into a polished, ready-to-submit PDF report.
"""

import json
import sys
import os
import re
import base64
import argparse
import textwrap
from io import BytesIO
from datetime import datetime

# ReportLab imports
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm, cm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Preformatted,
    Table, TableStyle, PageBreak, HRFlowable, Image,
    KeepTogether, ListFlowable, ListItem
)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# Pygments for syntax highlighting
from pygments import highlight
from pygments.lexers import PythonLexer, get_lexer_by_name
from pygments.formatters import HtmlFormatter
from pygments.token import Token

# Pillow for image handling
from PIL import Image as PILImage

# ─────────────────────────────────────────────
#  COLOUR PALETTE
# ─────────────────────────────────────────────
BRAND_BLUE   = colors.HexColor("#2563EB")
BRAND_INDIGO = colors.HexColor("#4F46E5")
CODE_BG      = colors.HexColor("#1E1E2E")   # dark bg for code
CODE_FG      = colors.HexColor("#CDD6F4")   # light text
OUT_BG       = colors.HexColor("#F0F4FF")
OUT_BORDER   = colors.HexColor("#C7D2FE")
ERR_BG       = colors.HexColor("#FFF1F2")
ERR_BORDER   = colors.HexColor("#FECDD3")
MD_CODE_BG   = colors.HexColor("#F1F5F9")
HEADER_BG    = colors.HexColor("#0F172A")
RULE_COLOR   = colors.HexColor("#E2E8F0")

# ─────────────────────────────────────────────
#  TOKEN → HEX  (minimal Monokai-like palette)
# ─────────────────────────────────────────────
TOKEN_COLORS = {
    Token.Keyword:            "#FF79C6",
    Token.Keyword.Namespace:  "#FF79C6",
    Token.Name.Builtin:       "#8BE9FD",
    Token.Name.Function:      "#50FA7B",
    Token.Name.Class:         "#50FA7B",
    Token.Name.Decorator:     "#FFB86C",
    Token.Literal.String:     "#F1FA8C",
    Token.Literal.String.Doc: "#F1FA8C",
    Token.Literal.Number:     "#BD93F9",
    Token.Comment:            "#6272A4",
    Token.Comment.Single:     "#6272A4",
    Token.Operator:           "#FF79C6",
    Token.Punctuation:        "#CDD6F4",
    Token.Name:               "#CDD6F4",
    Token.Text:               "#CDD6F4",
}

def token_to_hex(ttype):
    """Walk token type hierarchy to find a color."""
    while ttype:
        if ttype in TOKEN_COLORS:
            return TOKEN_COLORS[ttype]
        ttype = ttype.parent
    return "#CDD6F4"

# ─────────────────────────────────────────────
#  PAGE TEMPLATE (header + footer)
# ─────────────────────────────────────────────
class NotebookPageTemplate:
    def __init__(self, notebook_title, author=""):
        self.notebook_title = notebook_title
        self.author = author

    def __call__(self, canv, doc):
        canv.saveState()
        W, H = A4

        # ── TOP HEADER BAR ─────────────────────────────
        canv.setFillColor(HEADER_BG)
        canv.rect(0, H - 18*mm, W, 18*mm, fill=1, stroke=0)

        canv.setFont("Helvetica-Bold", 9)
        canv.setFillColor(colors.white)
        title_display = (self.notebook_title[:70] + "…") if len(self.notebook_title) > 70 else self.notebook_title
        canv.drawString(15*mm, H - 11*mm, title_display)

        canv.setFont("Helvetica", 8)
        canv.setFillColor(colors.HexColor("#94A3B8"))
        canv.drawRightString(W - 15*mm, H - 11*mm,
                             f"Generated {datetime.now().strftime('%d %b %Y')}")

        # ── BOTTOM FOOTER ──────────────────────────────
        canv.setStrokeColor(RULE_COLOR)
        canv.setLineWidth(0.5)
        canv.line(15*mm, 13*mm, W - 15*mm, 13*mm)

        canv.setFont("Helvetica", 8)
        canv.setFillColor(colors.HexColor("#64748B"))
        if self.author:
            canv.drawString(15*mm, 8*mm, self.author)
        canv.drawCentredString(W/2, 8*mm, "Jupyter Notebook Report")
        canv.drawRightString(W - 15*mm, 8*mm, f"Page {doc.page}")

        canv.restoreState()

# ─────────────────────────────────────────────
#  STYLE SHEET
# ─────────────────────────────────────────────
def build_styles():
    base = getSampleStyleSheet()
    styles = {}

    def s(name, **kw):
        styles[name] = ParagraphStyle(name, **kw)

    # Cover
    s("CoverTitle",   fontSize=28, fontName="Helvetica-Bold",
      textColor=colors.white, alignment=TA_CENTER, spaceAfter=6)
    s("CoverSubtitle",fontSize=13, fontName="Helvetica",
      textColor=colors.HexColor("#CBD5E1"), alignment=TA_CENTER, spaceAfter=4)
    s("CoverMeta",    fontSize=10, fontName="Helvetica",
      textColor=colors.HexColor("#94A3B8"), alignment=TA_CENTER, spaceAfter=4)

    # Headings
    for lvl, size, top, bot in [(1,20,18,8),(2,15,14,6),(3,12,10,5),(4,11,8,4)]:
        s(f"H{lvl}", fontSize=size, fontName="Helvetica-Bold",
          textColor=BRAND_BLUE if lvl==1 else colors.HexColor("#1E293B"),
          spaceBefore=top, spaceAfter=bot)

    # Body
    s("Body", fontSize=10, fontName="Helvetica",
      leading=16, spaceAfter=8, textColor=colors.HexColor("#1E293B"),
      alignment=TA_JUSTIFY)
    s("BulletItem", fontSize=10, fontName="Helvetica",
      leading=15, leftIndent=12, bulletIndent=0,
      spaceAfter=3, textColor=colors.HexColor("#1E293B"))
    s("InlineCode", fontSize=9, fontName="Courier",
      textColor=colors.HexColor("#7C3AED"),
      backColor=MD_CODE_BG)

    # Code / output labels
    s("CodeLabel", fontSize=7.5, fontName="Helvetica-Bold",
      textColor=colors.HexColor("#94A3B8"), spaceBefore=10, spaceAfter=2)
    s("OutputLabel", fontSize=7.5, fontName="Helvetica-Bold",
      textColor=colors.HexColor("#6366F1"), spaceBefore=4, spaceAfter=2)
    s("ErrorLabel", fontSize=7.5, fontName="Helvetica-Bold",
      textColor=colors.HexColor("#EF4444"), spaceBefore=4, spaceAfter=2)

    # Output text
    s("OutputText", fontSize=8.5, fontName="Courier",
      leading=13, textColor=colors.HexColor("#1E293B"),
      backColor=OUT_BG, leftIndent=6, rightIndent=6,
      spaceBefore=0, spaceAfter=0)
    s("ErrorText", fontSize=8.5, fontName="Courier",
      leading=13, textColor=colors.HexColor("#991B1B"),
      backColor=ERR_BG, leftIndent=6, rightIndent=6)

    # TOC
    s("TOCHeading", fontSize=16, fontName="Helvetica-Bold",
      textColor=BRAND_BLUE, spaceAfter=12, spaceBefore=8)
    s("TOCEntry1", fontSize=10, fontName="Helvetica",
      leftIndent=0, spaceAfter=4, textColor=colors.HexColor("#1E293B"))
    s("TOCEntry2", fontSize=9.5, fontName="Helvetica",
      leftIndent=12, spaceAfter=3, textColor=colors.HexColor("#475569"))

    return styles

# ─────────────────────────────────────────────
#  SYNTAX-HIGHLIGHTED CODE BLOCK
# ─────────────────────────────────────────────
def make_code_block(code_text, styles, lang="python"):
    """Return a Table containing syntax-highlighted code."""
    try:
        lexer = PythonLexer() if lang == "python" else get_lexer_by_name(lang)
    except Exception:
        lexer = PythonLexer()

    tokens = list(lexer.get_tokens(code_text))

    lines_of_spans = []
    current_line = []
    for ttype, value in tokens:
        hex_col = token_to_hex(ttype)
        for i, part in enumerate(value.split("\n")):
            if i > 0:
                lines_of_spans.append(current_line)
                current_line = []
            if part:
                current_line.append((part, hex_col))
    if current_line:
        lines_of_spans.append(current_line)

    MAX_CHARS = 110
    paragraphs = []
    for idx, spans in enumerate(lines_of_spans):
        # line number gutter
        ln = f'<font color="#4A4F6A" size="7">{idx+1:>3} </font>'
        body = ""
        for text_part, col in spans:
            escaped = (text_part.replace("&", "&amp;")
                                .replace("<", "&lt;")
                                .replace(">", "&gt;"))
            body += f'<font color="{col}">{escaped}</font>'
        xml = ln + body
        p = Paragraph(xml, ParagraphStyle(
            "CodeLine",
            fontName="Courier",
            fontSize=8.5,
            leading=13,
            textColor=CODE_FG,
            backColor=CODE_BG,
        ))
        paragraphs.append(p)

    if not paragraphs:
        paragraphs.append(Paragraph("", ParagraphStyle("Empty")))

    W = A4[0] - 30*mm   # usable width
    tbl = Table([[p] for p in paragraphs], colWidths=[W])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), CODE_BG),
        ("LEFTPADDING",  (0,0), (-1,-1), 8),
        ("RIGHTPADDING", (0,0), (-1,-1), 8),
        ("TOPPADDING",   (0,0), (-1,-1), 2),
        ("BOTTOMPADDING",(0,0), (-1,-1), 2),
        ("BOX", (0,0), (-1,-1), 0.5, colors.HexColor("#313244")),
        ("ROWBACKGROUNDS", (0,0), (-1,-1), [CODE_BG, colors.HexColor("#1A1A2E")]),
    ]))
    return tbl

# ─────────────────────────────────────────────
#  OUTPUT BLOCK
# ─────────────────────────────────────────────
def make_output_block(text, is_error=False):
    """Return a styled Table for cell output text."""
    bg  = ERR_BG     if is_error else OUT_BG
    bdr = ERR_BORDER if is_error else OUT_BORDER
    fg  = colors.HexColor("#991B1B") if is_error else colors.HexColor("#1E293B")

    # strip ANSI escape sequences
    ansi_re = re.compile(r'\x1b\[[0-9;]*m')
    text = ansi_re.sub('', text)
    text = text.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

    style = ParagraphStyle("OutLine", fontName="Courier", fontSize=8.5,
                           leading=13, textColor=fg)
    cells = [[Paragraph(line if line else " ", style)]
             for line in text.split("\n")]

    W = A4[0] - 30*mm
    tbl = Table(cells, colWidths=[W])
    tbl.setStyle(TableStyle([
        ("BACKGROUND",   (0,0),(-1,-1), bg),
        ("LEFTPADDING",  (0,0),(-1,-1), 8),
        ("RIGHTPADDING", (0,0),(-1,-1), 8),
        ("TOPPADDING",   (0,0),(-1,-1), 2),
        ("BOTTOMPADDING",(0,0),(-1,-1), 2),
        ("BOX", (0,0),(-1,-1), 0.5, bdr),
    ]))
    return tbl

# ─────────────────────────────────────────────
#  MARKDOWN PARSER  (lightweight)
# ─────────────────────────────────────────────
def parse_markdown(text, styles):
    """Convert markdown text into a list of ReportLab flowables."""
    flowables = []
    lines = text.split("\n")
    i = 0

    def escape(t):
        return t.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

    def inline_fmt(t):
        """Handle **bold**, *italic*, `code`, [link](url)."""
        t = escape(t)
        t = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', t)
        t = re.sub(r'\*(.+?)\*',     r'<i>\1</i>', t)
        t = re.sub(r'`(.+?)`',       r'<font name="Courier" color="#7C3AED">\1</font>', t)
        t = re.sub(r'\[(.+?)\]\((.+?)\)', r'<u>\1</u>', t)
        return t

    while i < len(lines):
        line = lines[i]

        # Headings
        m = re.match(r'^(#{1,4})\s+(.*)', line)
        if m:
            lvl = len(m.group(1))
            txt = inline_fmt(m.group(2))
            p = Paragraph(txt, styles[f"H{lvl}"])
            flowables.append(p)
            if lvl == 1:
                flowables.append(HRFlowable(width="100%", thickness=1,
                                            color=RULE_COLOR, spaceAfter=6))
            i += 1; continue

        # Horizontal rule
        if re.match(r'^[-*_]{3,}\s*$', line):
            flowables.append(HRFlowable(width="100%", thickness=0.5,
                                        color=RULE_COLOR, spaceBefore=6, spaceAfter=6))
            i += 1; continue

        # Fenced code block
        if line.strip().startswith("```"):
            lang = line.strip()[3:].strip() or "text"
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            code_text = "\n".join(code_lines)
            flowables.append(Spacer(1, 4))
            flowables.append(make_code_block(code_text, styles, lang))
            flowables.append(Spacer(1, 4))
            i += 1; continue

        # Unordered list
        if re.match(r'^[\-\*\+]\s+', line):
            items = []
            while i < len(lines) and re.match(r'^[\-\*\+]\s+', lines[i]):
                items.append(inline_fmt(lines[i][2:].strip()))
                i += 1
            lf = ListFlowable(
                [ListItem(Paragraph(it, styles["BulletItem"]), bulletColor=BRAND_BLUE)
                 for it in items],
                bulletType='bullet', leftIndent=16
            )
            flowables.append(lf)
            continue

        # Ordered list
        if re.match(r'^\d+\.\s+', line):
            items = []
            while i < len(lines) and re.match(r'^\d+\.\s+', lines[i]):
                items.append(inline_fmt(re.sub(r'^\d+\.\s+','',lines[i])))
                i += 1
            lf = ListFlowable(
                [ListItem(Paragraph(it, styles["BulletItem"])) for it in items],
                bulletType='1', leftIndent=16
            )
            flowables.append(lf)
            continue

        # Blank line
        if not line.strip():
            flowables.append(Spacer(1, 6))
            i += 1; continue

        # Normal paragraph (accumulate until blank)
        para_lines = []
        while i < len(lines) and lines[i].strip():
            para_lines.append(inline_fmt(lines[i]))
            i += 1
        if para_lines:
            flowables.append(Paragraph(" ".join(para_lines), styles["Body"]))

    return flowables

# ─────────────────────────────────────────────
#  NOTEBOOK PARSER
# ─────────────────────────────────────────────
def load_notebook(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def get_source(cell):
    src = cell.get("source", [])
    return "".join(src) if isinstance(src, list) else src

def get_metadata(nb):
    meta = nb.get("metadata", {})
    kernel = meta.get("kernelspec", {})
    lang_info = meta.get("language_info", {})
    return {
        "kernel": kernel.get("display_name", "Unknown"),
        "language": lang_info.get("name", "python"),
        "version": lang_info.get("version", ""),
    }

# ─────────────────────────────────────────────
#  CELL → FLOWABLES
# ─────────────────────────────────────────────
def render_markdown_cell(source, styles):
    flowables = []
    flowables += parse_markdown(source, styles)
    return flowables

def render_code_cell(source, outputs, cell_idx, styles):
    flowables = []

    # Code label
    flowables.append(Paragraph(
        f'<font color="#6366F1">In [{cell_idx}]:</font>',
        styles["CodeLabel"]))

    # Code block
    flowables.append(make_code_block(source, styles))

    # Outputs
    for out in outputs:
        out_type = out.get("output_type", "")

        if out_type in ("stream",):
            txt = "".join(out.get("text", []))
            is_err = out.get("name","") == "stderr"
            if txt.strip():
                lbl = "stderr:" if is_err else f"Out [{cell_idx}]:"
                lbl_style = styles["ErrorLabel"] if is_err else styles["OutputLabel"]
                flowables.append(Paragraph(lbl, lbl_style))
                flowables.append(make_output_block(txt, is_err))

        elif out_type in ("execute_result", "display_data"):
            data = out.get("data", {})

            # Image
            for mime in ("image/png", "image/jpeg", "image/gif"):
                if mime in data:
                    img_data = data[mime]
                    if isinstance(img_data, list):
                        img_data = "".join(img_data)
                    try:
                        raw = base64.b64decode(img_data)
                        pil = PILImage.open(BytesIO(raw))
                        buf = BytesIO()
                        pil.save(buf, format="PNG")
                        buf.seek(0)
                        usable_w = A4[0] - 30*mm
                        iw, ih = pil.size
                        ratio = min(usable_w / iw, 120*mm / ih)
                        flowables.append(Spacer(1, 4))
                        flowables.append(Image(buf, width=iw*ratio, height=ih*ratio))
                        flowables.append(Spacer(1, 4))
                    except Exception:
                        pass
                    break

            # Text/html plain
            if "text/plain" in data:
                txt = "".join(data["text/plain"])
                if txt.strip():
                    flowables.append(Paragraph(
                        f'Out [{cell_idx}]:', styles["OutputLabel"]))
                    flowables.append(make_output_block(txt))

        elif out_type == "error":
            ename = out.get("ename","Error")
            evalue= out.get("evalue","")
            tb    = "\n".join(out.get("traceback",[]))
            ansi_re = re.compile(r'\x1b\[[0-9;]*m')
            tb = ansi_re.sub('', tb)
            full = f"{ename}: {evalue}\n\n{tb}"
            flowables.append(Paragraph("Error:", styles["ErrorLabel"]))
            flowables.append(make_output_block(full, is_error=True))

    flowables.append(Spacer(1, 8))
    return flowables

# ─────────────────────────────────────────────
#  COVER PAGE
# ─────────────────────────────────────────────
def make_cover(nb_title, meta, styles):
    flowables = []
    W, H = A4

    # Big coloured banner
    banner_data = [[Paragraph("&nbsp;", styles["CoverTitle"])]]
    banner = Table(banner_data, colWidths=[W - 30*mm])
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0,0),(-1,-1), BRAND_INDIGO),
        ("TOPPADDING",    (0,0),(-1,-1), 40),
        ("BOTTOMPADDING", (0,0),(-1,-1), 40),
    ]))

    # Title inside a blue box
    title_cell = [
        [Paragraph(nb_title, styles["CoverTitle"])],
        [Paragraph("Jupyter Notebook Report", styles["CoverSubtitle"])],
    ]
    title_tbl = Table(title_cell, colWidths=[W - 30*mm])
    title_tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0,0),(-1,-1), BRAND_INDIGO),
        ("TOPPADDING",    (0,0),(-1,-1), 50),
        ("BOTTOMPADDING", (0,0),(-1,-1), 50),
        ("LEFTPADDING",   (0,0),(-1,-1), 20),
        ("RIGHTPADDING",  (0,0),(-1,-1), 20),
    ]))
    flowables.append(title_tbl)
    flowables.append(Spacer(1, 20))

    # Meta table
    meta_rows = [
        ["Kernel:",   meta.get("kernel","—")],
        ["Language:", f"{meta.get('language','—')} {meta.get('version','')}".strip()],
        ["Generated:", datetime.now().strftime("%d %B %Y, %H:%M")],
    ]
    mt = Table(meta_rows, colWidths=[40*mm, 100*mm])
    mt.setStyle(TableStyle([
        ("FONTNAME",    (0,0),(-1,-1), "Helvetica"),
        ("FONTSIZE",    (0,0),(-1,-1), 10),
        ("FONTNAME",    (0,0),(0,-1),  "Helvetica-Bold"),
        ("TEXTCOLOR",   (0,0),(0,-1),  BRAND_BLUE),
        ("TEXTCOLOR",   (1,0),(1,-1),  colors.HexColor("#1E293B")),
        ("TOPPADDING",  (0,0),(-1,-1), 5),
        ("BOTTOMPADDING",(0,0),(-1,-1),5),
        ("ROWBACKGROUNDS",(0,0),(-1,-1),[colors.white, colors.HexColor("#F8FAFC")]),
        ("BOX",         (0,0),(-1,-1), 0.5, RULE_COLOR),
        ("INNERGRID",   (0,0),(-1,-1), 0.25, RULE_COLOR),
    ]))
    flowables.append(mt)
    flowables.append(PageBreak())
    return flowables

# ─────────────────────────────────────────────
#  TOC ENTRY COLLECTOR
# ─────────────────────────────────────────────
class BookmarkParagraph(Paragraph):
    """Paragraph that also registers a PDF bookmark/TOC entry."""
    def __init__(self, text, style, toc, level, clean_text):
        super().__init__(text, style)
        self.toc = toc
        self.level = level
        self.clean_text = clean_text

    def draw(self):
        super().draw()

# ─────────────────────────────────────────────
#  MAIN AGENT
# ─────────────────────────────────────────────
def convert_notebook(ipynb_path, output_path=None, author=""):
    print(f"[nb2pdf] Loading: {ipynb_path}")
    nb = load_notebook(ipynb_path)
    meta = get_metadata(nb)
    nb_title = os.path.splitext(os.path.basename(ipynb_path))[0].replace("_"," ").replace("-"," ").title()
    cells = nb.get("cells", [])

    if output_path is None:
        output_path = os.path.splitext(ipynb_path)[0] + ".pdf"

    styles = build_styles()
    page_cb = NotebookPageTemplate(nb_title, author)

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=15*mm, rightMargin=15*mm,
        topMargin=25*mm,  bottomMargin=20*mm,
        title=nb_title,
        author=author or "nb2pdf agent",
        subject="Jupyter Notebook PDF Export",
    )

    story = []

    # 1) Cover
    story += make_cover(nb_title, meta, styles)

    # 2) Table of Contents placeholder
    story.append(Paragraph("Table of Contents", styles["TOCHeading"]))
    toc = TableOfContents()
    toc.levelStyles = [styles["TOCEntry1"], styles["TOCEntry2"]]
    story.append(toc)
    story.append(PageBreak())

    # 3) Cells
    code_idx = 1
    for cell in cells:
        ctype = cell.get("cell_type","")
        source = get_source(cell)
        if not source.strip() and ctype == "code":
            code_idx += 1
            continue

        if ctype == "markdown":
            story += render_markdown_cell(source, styles)

        elif ctype == "code":
            outputs = cell.get("outputs", [])
            story += render_code_cell(source, outputs, code_idx, styles)
            code_idx += 1

    # 4) Build with two-pass for TOC
    def _build():
        doc.multiBuild(story, onFirstPage=page_cb, onLaterPages=page_cb)

    _build()
    print(f"[nb2pdf] ✓ PDF saved → {output_path}")
    return output_path

# ─────────────────────────────────────────────
#  CLI ENTRY POINT
# ─────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="nb2pdf — Convert Jupyter Notebooks to professional PDFs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples:
              python nb2pdf_agent.py notebook.ipynb
              python nb2pdf_agent.py notebook.ipynb -o report.pdf
              python nb2pdf_agent.py notebook.ipynb --author "Jane Doe"
        """)
    )
    parser.add_argument("notebook", help="Path to .ipynb file")
    parser.add_argument("-o", "--output", default=None,
                        help="Output PDF path (default: same dir as notebook)")
    parser.add_argument("--author", default="",
                        help="Author name shown in footer")
    args = parser.parse_args()

    if not os.path.isfile(args.notebook):
        print(f"[nb2pdf] ERROR: File not found: {args.notebook}")
        sys.exit(1)
    if not args.notebook.endswith(".ipynb"):
        print("[nb2pdf] WARNING: File does not have .ipynb extension")

    convert_notebook(args.notebook, args.output, args.author)

if __name__ == "__main__":
    main()