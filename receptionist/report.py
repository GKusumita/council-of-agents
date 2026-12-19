"""A4 daily call register for the local receptionist."""
from datetime import date
from functools import lru_cache
from io import BytesIO
import os
from pathlib import Path
from threading import Lock
import unicodedata
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, Table

NAVY = HexColor("#142E38")
TEAL = HexColor("#08756A")
AMBER = HexColor("#9D450F")
GREY = HexColor("#4C6570")
LINE = HexColor("#D4E1E3")
MINT = HexColor("#EAF6F3")
PAGE_W, PAGE_H = A4
MARGIN = 38
WIDTH = PAGE_W - 2 * MARGIN
REGULAR, BOLD = "ReceptionRegular", "ReceptionBold"
# ReportLab caches font subsets globally. The archive and HTTP route may run together.
_render_lock = Lock()


@lru_cache(maxsize=1)
def _fonts():
    """Use ReportLab's bundled Latin faces plus installed Indian-script fonts."""
    pdfmetrics.registerFont(TTFont(REGULAR, "Vera.ttf"))
    pdfmetrics.registerFont(TTFont(BOLD, "VeraBd.ttf"))
    paths = [Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts/Nirmala.ttc"]
    for script in ("Devanagari", "Bengali", "Gujarati", "Gurmukhi", "Kannada",
                   "Malayalam", "Oriya", "Tamil", "Telugu"):
        paths.append(Path("/usr/share/fonts/truetype/noto") / f"NotoSans{script}-Regular.ttf")
    names = []
    for path in paths:
        if not path.is_file():
            continue
        name = f"ReceptionScript{len(names)}"
        pdfmetrics.registerFont(TTFont(name, str(path)))
        names.append(name)
    return names


def _markup(value, font):
    """Only code-generated markup reaches Paragraph, including for pasted HTML."""
    value = unicodedata.normalize("NFC", " ".join(str(value or "").split()))
    fonts = [font, *_fonts()]
    parts = []
    glyphs = {name: pdfmetrics.getFont(name).face.charToGlyph for name in fonts}
    for token in value.split():
        word = "".join(c for c in token if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co"))
        if not word:
            continue
        # Shape a word in one font, including digits and punctuation next to a rupee sign.
        face = next((name for name in fonts if all(ord(c) in glyphs[name] for c in word)), None)
        if face:
            parts.append(escape(word) if face == font else f'<font name="{face}">{escape(word)}</font>')
        else:
            # Keep supported characters readable even when the font lacks an emoji.
            run = []
            active = font
            for char in word:
                face = next((name for name in fonts if ord(char) in glyphs[name]), None)
                if face is None:
                    char, face = ("Rs " if char == "₹" else f"[U+{ord(char):04X}]"), font
                if active != face:
                    if run:
                        parts.append(f'<font name="{active}">{"".join(run)}</font>')
                    active, run = face, []
                run.append(escape(char))
            parts.append(f'<font name="{active}">{"".join(run)}</font>')
    return " ".join(parts) or "-"


def _text(value, size=9, color=NAVY, bold=False):
    font = BOLD if bold else REGULAR
    style = ParagraphStyle("report", fontName=font, fontSize=size, leading=size * 1.5,
                           textColor=color, shaping=True, splitLongWords=True, allowOrphans=1)
    return Paragraph(_markup(value, font), style)


def _page(canvas, doc, business, day):
    canvas.saveState()
    canvas.setFillColor(TEAL)
    canvas.rect(MARGIN, PAGE_H - 33, 30, 3, fill=1, stroke=0)
    name = _text(business, 11, TEAL, bold=True)
    width = WIDTH - 145
    _, height = name.wrap(width, 34)
    if height > 34:
        name = name.split(width, 34)[0]
        _, height = name.wrap(width, 34)
    name.drawOn(canvas, MARGIN, PAGE_H - 41 - height)
    canvas.setFont(REGULAR, 9)
    canvas.setFillColor(GREY)
    canvas.drawRightString(PAGE_W - MARGIN, PAGE_H - 53, day.strftime("%d %B %Y"))
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(.6)
    canvas.line(MARGIN, 51, PAGE_W - MARGIN, 51)
    canvas.setFont(REGULAR, 8)
    canvas.drawString(MARGIN, 33, "Private customer records   /   Times in IST")
    canvas.drawRightString(PAGE_W - MARGIN, 33, f"Page {doc.page}")
    canvas.restoreState()


def _metrics(report):
    fields = [("calls", "Missed calls"), ("qualified", "Qualified"),
              ("escalated", "Escalated"), ("resolved", "Resolved")]
    cells = [[_text(str(report[key]), 18, TEAL, True), _text(label, 9, GREY)] for key, label in fields]
    return Table([cells], colWidths=[WIDTH / 4] * 4, style=[
        ("BACKGROUND", (0, 0), (-1, -1), MINT),
        ("LEFTPADDING", (0, 0), (-1, -1), 15),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
    ])


class _RegisterTable(LongTable):
    def split(self, availWidth, availHeight):
        # Don't repeat the header to fit a fragment of the next call at the foot
        # of this page. Allow very long messages to split on a fresh page.
        self.splitInRow = int(availHeight > 400)
        return super().split(availWidth, availHeight)


def _register(rows):
    headings = ("Time", "Caller", "Request and follow-up", "Status")
    data = [[_text(title, 8.5, HexColor("#FFFFFF"), True) for title in headings]]
    for row in rows:
        caller = [_text(row["name"] or "Name pending", bold=True), _text(row["phone"], 8.5, GREY)]
        details = []
        if row["need"]:
            details.append(_text(row["need"]))
        for key, label in (("question", "Asked"), ("resolution", "Owner reply")):
            if row[key]:
                details.append(_text(f"{label} - {row[key]}", color=GREY))
        status = row["status"]
        color = {"Owner needed": AMBER, "Qualified": TEAL, "Resolved": TEAL}.get(status, GREY)
        data.append([_text(row["time"]), caller, details or [_text("Request pending", color=GREY)],
                     _text(status, 8.5, color, bold=True)])
    return _RegisterTable(data, colWidths=[50, 116, WIDTH - 282, 116], repeatRows=1, style=[
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("LINEBELOW", (0, 1), (-1, -1), .5, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ])


def daily_pdf(report: dict) -> bytes:
    """Render the given snapshot in memory. No contact data is written to disk here."""
    day = date.fromisoformat(report["day"])
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=MARGIN - 6, rightMargin=MARGIN - 6,
                            topMargin=74, bottomMargin=58, title=f"Daily call report - {day}")

    def page(canvas, document):
        _page(canvas, document, report["business"], day)

    with _render_lock:
        _fonts()
        story = [_text("Daily call report", 23, bold=True), Spacer(1, 12), _metrics(report), Spacer(1, 24)]
        rows = report["rows"]
        if rows:
            pending = sum(row["status"] == "Owner needed" for row in rows)
            label = "1 caller needs an owner reply" if pending == 1 else f"{pending} callers need an owner reply"
            story.extend([_text("Missed call register", 13, bold=True),
                          _text(label if pending else "No owner replies pending", color=AMBER if pending else GREY),
                          Spacer(1, 12), _register(rows)])
        else:
            story.append(_text("No missed calls were recorded on this day.", 11, GREY))
        doc.build(story, onFirstPage=page, onLaterPages=page)
    return output.getvalue()
