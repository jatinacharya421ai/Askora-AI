"""Styled A4 reports. Model text is always escaped before layout."""

import io
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    ListFlowable,
    ListItem,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
)

from .specs import ReportSpec

INK, MUTED, ACCENT, COVER = (HexColor(c) for c in ("#1a1d21", "#5f6b76", "#0e7c8c", "#0d1114"))
MARGIN = 22 * mm
# The built-in PDF fonts lack characters such as the rupee sign.
FONT_PAIRS = (
    (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
)


@lru_cache(maxsize=1)
def _fonts() -> tuple[str, str]:
    for regular, bold in FONT_PAIRS:
        if Path(regular).is_file() and Path(bold).is_file():
            pdfmetrics.registerFont(TTFont("Report", regular))
            pdfmetrics.registerFont(TTFont("Report-Bold", bold))
            return "Report", "Report-Bold"
    return "Helvetica", "Helvetica-Bold"


def build_pdf(spec: ReportSpec, now: datetime | None = None) -> bytes:
    regular, bold = _fonts()
    body = ParagraphStyle("body", fontName=regular, fontSize=10.5, leading=16, textColor=INK, spaceAfter=8)
    heading = ParagraphStyle(
        "heading", fontName=bold, fontSize=15, leading=20, textColor=ACCENT, spaceBefore=14, spaceAfter=6,
        keepWithNext=1,
    )  # fmt: skip
    cover_title = ParagraphStyle(
        "cover-title", fontName=bold, fontSize=30, leading=37, textColor=HexColor("#ffffff"), spaceAfter=12
    )
    cover_text = ParagraphStyle(
        "cover-text", fontName=regular, fontSize=13, leading=19, textColor=HexColor("#a9c6cc"), spaceAfter=10
    )

    def cover_page(canvas, _):
        canvas.saveState()
        canvas.setFillColor(COVER)
        canvas.rect(0, 0, *A4, stroke=0, fill=1)
        canvas.setFillColor(HexColor("#35c4d7"))
        canvas.rect(MARGIN, A4[1] - 78 * mm, 24 * mm, 1.6 * mm, stroke=0, fill=1)
        canvas.restoreState()

    def body_page(canvas, document):
        canvas.saveState()
        canvas.setFont(regular, 8.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(MARGIN, 12 * mm, "Askora AI")
        canvas.drawRightString(A4[0] - MARGIN, 12 * mm, f"Page {document.page}")
        canvas.restoreState()

    buffer = io.BytesIO()
    document = BaseDocTemplate(buffer, pagesize=A4, title=spec.title, author="Askora AI")
    width = A4[0] - 2 * MARGIN
    document.addPageTemplates(
        [
            PageTemplate("cover", [Frame(MARGIN, 40 * mm, width, A4[1] - 126 * mm)], onPage=cover_page),
            PageTemplate("body", [Frame(MARGIN, 20 * mm, width, A4[1] - 42 * mm)], onPage=body_page),
        ]
    )

    def text(value: str, style: ParagraphStyle) -> Paragraph:
        return Paragraph(escape(value).replace("\n", "<br/>"), style)

    date = (now or datetime.now(UTC)).strftime("%d %B %Y")
    story = [text(spec.title[:200], cover_title)]
    if spec.subtitle.strip():
        story.append(text(spec.subtitle[:300], cover_text))
    story += [text(date, cover_text), NextPageTemplate("body"), PageBreak()]
    story += [text("Introduction", heading), text(spec.introduction, body)]
    for section in spec.sections:
        story.append(text(section.heading, heading))
        story += [text(p, body) for p in section.paragraphs if p.strip()]
        bullets = [ListItem(text(b, body)) for b in section.bullets if b.strip()]
        if bullets:
            story.append(
                ListFlowable(
                    bullets,
                    bulletType="bullet",
                    start="•",
                    leftIndent=14,
                    bulletColor=ACCENT,
                    bulletFontName=regular,
                    bulletFontSize=12,
                )
            )
            story.append(Spacer(1, 4))
    story += [text("Conclusion", heading), text(spec.conclusion, body)]
    document.build(story)
    return buffer.getvalue()
