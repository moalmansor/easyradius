"""A report on paper: one table over A4 pages, in both directions of writing."""

import io
from collections.abc import Sequence
from importlib.resources import files

from fpdf import FPDF

FONT = "Plex"
_MARGIN = 14.0
_ROW = 7.5


class _Page(FPDF):
    def __init__(self, right_to_left: bool) -> None:
        super().__init__(unit="mm", format="A4")
        folder = files("easyradius").joinpath("data/fonts")
        self.add_font(FONT, "", str(folder.joinpath("IBMPlexSansArabic-Regular.ttf")))
        self.add_font(FONT, "B", str(folder.joinpath("IBMPlexSansArabic-Bold.ttf")))
        self.right_to_left = right_to_left
        self.set_auto_page_break(False)
        self.set_margin(0)

    def footer(self) -> None:
        self.set_font(FONT, "", 8)
        self.set_text_color(110)
        self.set_xy(0, 286)
        self.cell(210, 4, str(self.page_no()), align="C")
        self.set_text_color(0)

    def say(
        self, x: float, y: float, width: float, text: str, size: float, *, bold: bool = False, end: bool = False
    ) -> None:
        """One line inside its column. What does not fit is cut, with three dots."""
        self.set_font(FONT, "B" if bold else "", size)
        # Arabic letters run from the right, a number or a Latin name from the left, whatever the page does.
        arabic = any("\u0600" <= c <= "\u06ff" for c in text)
        self.set_text_shaping(use_shaping_engine=True, direction="rtl" if arabic else "ltr")
        if self.get_string_width(text) > width:
            while text and self.get_string_width(text + "…") > width:
                text = text[:-1]
            text += "…"
        self.set_xy(x, y)
        self.cell(width, size * 0.45, text, align="R" if end != self.right_to_left else "L")


def table(
    organization: str, title: str, period: str, head: Sequence[str], rows: Sequence[Sequence[str]],
    numbers: Sequence[bool],
    empty: str, logo: bytes | None = None, *, right_to_left: bool = False,
) -> bytes:  # fmt: skip
    """`numbers` says which columns are numbers; they stand at the end of their column."""
    page = _Page(right_to_left)
    page.set_title(f"{organization} - {title}")
    wide = 210 - 2 * _MARGIN
    shares = [1.0 if n else 1.8 for n in numbers]
    widths = [wide * s / sum(shares) for s in shares]
    places, at = [], _MARGIN
    for width in widths:
        places.append(210 - at - width if right_to_left else at)
        at += width

    def line(y: float, cells: Sequence[str], *, bold: bool = False) -> None:
        for x, width, cell, number in zip(places, widths, cells, numbers, strict=True):
            page.say(x + 1, y, width - 2, cell, 8 if bold else 8.5, bold=bold, end=number)

    def start(first: bool) -> float:
        page.add_page()
        y = _MARGIN
        if first:
            if logo:
                page.image(
                    io.BytesIO(logo),
                    _MARGIN if right_to_left else 210 - _MARGIN - 30,
                    y,
                    30,
                    14,
                    keep_aspect_ratio=True,
                )
            x = _MARGIN + 40 if right_to_left else _MARGIN
            page.say(x, y, wide - 40, organization, 10)
            page.say(x, y + 6, wide - 40, title, 16, bold=True)
            page.say(x, y + 15, wide - 40, period, 10)
            y += 26
        line(y, head, bold=True)
        page.set_draw_color(120)
        page.line(_MARGIN, y + 5.2, 210 - _MARGIN, y + 5.2)
        return y + 7.5

    y = start(True)
    page.set_draw_color(225)
    for cells in rows:
        if y > 275:
            y = start(False)
            page.set_draw_color(225)
        line(y, cells)
        page.line(_MARGIN, y + 5.4, 210 - _MARGIN, y + 5.4)
        y += _ROW
    if not rows:
        page.say(_MARGIN, y + 2, wide, empty, 10)
    return bytes(page.output())
