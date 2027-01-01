"""Vouchers on paper: cards for A4 pages, or one after the other for a receipt printer."""

import io
from dataclasses import dataclass
from importlib.resources import files
from typing import Literal

import segno
from fpdf import FPDF

Layout = Literal["a4", "receipt"]
FONT = "Plex"


@dataclass(frozen=True)
class Card:
    code: str
    qr: str  # the code, or an address with the code in it


@dataclass(frozen=True)
class Look:
    organization: str
    wifi: str | None  # a line with the name of the Wi-Fi
    how: str  # "Type this code on the login page"
    facts: str  # "1 day · 5 Mbps"
    use_before: str | None
    logo: bytes | None
    right_to_left: bool


def shown(code: str) -> str:
    return f"{code[:4]}-{code[4:]}".upper() if len(code) == 8 else code.upper()


def _document(size: tuple[float, float], look: Look) -> FPDF:
    pdf = FPDF(unit="mm", format=size)
    folder = files("easyradius").joinpath("data/fonts")
    pdf.add_font(FONT, "", str(folder.joinpath("IBMPlexSansArabic-Regular.ttf")))
    pdf.add_font(FONT, "B", str(folder.joinpath("IBMPlexSansArabic-Bold.ttf")))
    pdf.set_text_shaping(use_shaping_engine=True, direction="rtl" if look.right_to_left else "ltr")
    pdf.set_auto_page_break(False)
    pdf.set_margin(0)
    pdf.set_title(look.organization)
    return pdf


def _line(pdf: FPDF, x: float, y: float, width: float, text: str, size: float, bold: bool = False) -> None:
    """One line in the middle. A long text gets smaller, so it never leaves the card."""
    pdf.set_font(FONT, "B" if bold else "", size)
    while size > 5 and pdf.get_string_width(text) > width - 4:
        size -= 0.5
        pdf.set_font(FONT, "B" if bold else "", size)
    pdf.set_xy(x, y)
    pdf.cell(width, size * 0.45, text, align="C")


def _qr(pdf: FPDF, x: float, y: float, size: float, text: str) -> None:
    """Drawn as squares, so it stays sharp on every printer."""
    matrix = segno.make(text, error="m", micro=False).matrix
    step = size / len(matrix)
    pdf.set_fill_color(0)
    for row, line in enumerate(matrix):
        start = None
        for place, dark in enumerate([*line, 0]):
            if dark and start is None:
                start = place
            elif not dark and start is not None:
                pdf.rect(x + start * step, y + row * step, (place - start) * step, step, "F")
                start = None


def _draw(pdf: FPDF, card: Card, look: Look, x: float, y: float, width: float, qr: float) -> None:
    top = y + 3
    if look.logo:
        pdf.image(io.BytesIO(look.logo), x + width / 2 - 10, top, 20, 8, keep_aspect_ratio=True)
        top += 9
    _line(pdf, x, top, width, look.organization, 10, bold=True)
    if look.wifi:
        _line(pdf, x, top + 5, width, look.wifi, 7.5)
    _qr(pdf, x + (width - qr) / 2, top + 10.5, qr, card.qr)
    below = top + 12 + qr
    pdf.set_text_shaping(use_shaping_engine=True, direction="ltr")
    _line(pdf, x, below, width, shown(card.code), 15, bold=True)
    pdf.set_text_shaping(use_shaping_engine=True, direction="rtl" if look.right_to_left else "ltr")
    _line(pdf, x, below + 7.5, width, look.how, 6.5)
    _line(pdf, x, below + 11, width, look.facts, 7.5)
    if look.use_before:
        _line(pdf, x, below + 14.5, width, look.use_before, 6.5)


def make(cards: list[Card], look: Look, layout: Layout) -> bytes:
    """A4: 12 cards on a page, with lines to cut. Receipt: 80 mm wide paper, one card after the other."""
    qr = 20.0
    height = 52.0 + (9 if look.logo else 0) + (4 if look.use_before else 0)
    if layout == "receipt":
        pdf = _document((80, height + 4), look)
        for card in cards:
            pdf.add_page()
            _draw(pdf, card, look, 0, 0, 80, qr)
        return bytes(pdf.output())
    pdf = _document((210, 297), look)
    across, down = 3, 4
    width, tall = 210 / across, 297 / down
    for number, card in enumerate(cards):
        place = number % (across * down)
        if place == 0:
            pdf.add_page()
            pdf.set_draw_color(190)
            pdf.set_line_width(0.1)
            pdf.set_dash_pattern(dash=1, gap=1)
            for i in range(1, across):
                pdf.line(width * i, 0, width * i, 297)
            for i in range(1, down):
                pdf.line(0, tall * i, 210, tall * i)
            pdf.set_dash_pattern()
        _draw(pdf, card, look, width * (place % across), tall * (place // across) + 2, width, qr)
    return bytes(pdf.output())
