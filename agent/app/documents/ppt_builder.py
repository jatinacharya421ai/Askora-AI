"""Widescreen decks with a dark cover, numbered cards and stat tiles."""

import io

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR
from pptx.util import Inches, Pt

from .specs import DeckSpec, Slide

WIDTH, HEIGHT = Inches(13.333), Inches(7.5)
LEFT, CONTENT_WIDTH = Inches(0.8), Inches(11.73)
DARK, INK = RGBColor(0x0D, 0x11, 0x14), RGBColor(0x1A, 0x1D, 0x21)
ACCENT, CARD = RGBColor(0x0E, 0x7C, 0x8C), RGBColor(0xF0, 0xF5, 0xF6)
WHITE, PALE = RGBColor(0xFF, 0xFF, 0xFF), RGBColor(0xA9, 0xC6, 0xCC)
MAX_BULLETS, MAX_STATS, MAX_CLOSING = 6, 4, 5


def build_deck(spec: DeckSpec) -> bytes:
    deck = Presentation()
    deck.slide_width, deck.slide_height = WIDTH, HEIGHT
    _cover(deck, spec)
    for number, slide in enumerate(spec.slides, start=2):
        stats = [s for s in slide.stats if s.value.strip() or s.label.strip()][:MAX_STATS]
        if slide.type == "stats" and stats:
            _stats(deck, slide, stats, number)
        elif slide.type == "conclusion":
            _closing(deck, slide, number)
        else:
            _bullets(deck, slide, number)
    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


def _page(deck, background: RGBColor):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = background
    return slide


def _shape(page, kind, left, top, width, height, color: RGBColor):
    shape = page.shapes.add_shape(kind, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _text(page, value, left, top, width, height, size, color, *, bold=False, anchor=MSO_ANCHOR.TOP):
    frame = page.shapes.add_textbox(left, top, width, height).text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    run = frame.paragraphs[0].add_run()
    run.text = value
    run.font.size, run.font.bold, run.font.color.rgb, run.font.name = Pt(size), bold, color, "Calibri"


def _fit(value: str, large: int, small: int, limit: int) -> int:
    return large if len(value) <= limit else small


def _cover(deck, spec: DeckSpec) -> None:
    page = _page(deck, DARK)
    _shape(
        page, MSO_SHAPE.RECTANGLE, LEFT, Inches(2.2), Inches(1.2), Inches(0.08), RGBColor(0x35, 0xC4, 0xD7)
    )
    size = _fit(spec.title, 48, 34, 60)
    _text(page, spec.title[:200], LEFT, Inches(2.45), CONTENT_WIDTH, Inches(2.2), size, WHITE, bold=True)
    if spec.subtitle.strip():
        _text(page, spec.subtitle[:240], LEFT, Inches(4.8), CONTENT_WIDTH, Inches(1.2), 20, PALE)


def _heading(page, title: str, number: int, color: RGBColor = INK) -> None:
    size = _fit(title, 32, 24, 55)
    _text(page, title, LEFT, Inches(0.5), CONTENT_WIDTH, Inches(1), size, color, bold=True,
          anchor=MSO_ANCHOR.MIDDLE)  # fmt: skip
    _text(page, str(number), Inches(12.3), Inches(6.95), Inches(0.6), Inches(0.35), 11, ACCENT)


def _bullets(deck, slide: Slide, number: int) -> None:
    page = _page(deck, WHITE)
    _heading(page, slide.title, number)
    items = [b.strip() for b in slide.bullets if b.strip()][:MAX_BULLETS]
    if not items:
        items = [f"{s.value} {s.label}".strip() for s in slide.stats][:MAX_BULLETS]
    step = Inches(5.2) // max(len(items), 4)
    for index, item in enumerate(items):
        top = Inches(1.7) + step * index
        height = step - Inches(0.14)
        _shape(page, MSO_SHAPE.RECTANGLE, LEFT, top, CONTENT_WIDTH, height, CARD)
        _text(page, str(index + 1), LEFT + Inches(0.2), top, Inches(0.6), height, 20, ACCENT, bold=True,
              anchor=MSO_ANCHOR.MIDDLE)  # fmt: skip
        size = _fit(item, 18, 14, 110)
        _text(page, item, LEFT + Inches(0.85), top, CONTENT_WIDTH - Inches(1.1), height, size, INK,
              anchor=MSO_ANCHOR.MIDDLE)  # fmt: skip


def _stats(deck, slide: Slide, stats, number: int) -> None:
    page = _page(deck, WHITE)
    _heading(page, slide.title, number)
    gap = Inches(0.3)
    width = (CONTENT_WIDTH - gap * (len(stats) - 1)) // len(stats)
    for index, stat in enumerate(stats):
        left = LEFT + (width + gap) * index
        _shape(page, MSO_SHAPE.RECTANGLE, left, Inches(2.2), width, Inches(3.4), CARD)
        inner = width - Inches(0.5)
        size = _fit(stat.value, 44, 26, 7)
        _text(page, stat.value, left + Inches(0.25), Inches(2.5), inner, Inches(1.2), size, ACCENT, bold=True,
              anchor=MSO_ANCHOR.BOTTOM)  # fmt: skip
        _text(page, stat.label, left + Inches(0.25), Inches(3.8), inner, Inches(1.6), 16, INK)


def _closing(deck, slide: Slide, number: int) -> None:
    page = _page(deck, DARK)
    _heading(page, slide.title, number, WHITE)
    items = [b.strip() for b in slide.bullets if b.strip()][:MAX_CLOSING]
    for index, item in enumerate(items):
        top = Inches(1.9) + Inches(0.95) * index
        _shape(page, MSO_SHAPE.RECTANGLE, LEFT, top + Inches(0.12), Inches(0.08), Inches(0.5), ACCENT)
        size = _fit(item, 20, 15, 100)
        _text(page, item, LEFT + Inches(0.3), top, CONTENT_WIDTH - Inches(0.3), Inches(0.8), size, WHITE,
              anchor=MSO_ANCHOR.MIDDLE)  # fmt: skip
