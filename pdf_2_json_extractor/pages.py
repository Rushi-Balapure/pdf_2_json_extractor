"""
Reading pages of an open document, with OCR for pages that have no text layer.
"""

import math
from collections import Counter
from collections.abc import Iterator
from typing import Any, NamedTuple

import pymupdf

from .exceptions import PDFProcessingError
from .headings import FontUsage, measure_fonts
from .lines import TextLine, parse_lines

# PyMuPDF 2.x renders the page for OCR and defaults to 72 dpi, which garbles body text.
OCR_DPI = 300
MIN_OCR_DPI = 72
MAX_OCR_PIXELS = 25_000_000  # an A3 page at 300 dpi has 17 million
MAX_OCR_SIDE = 32_000  # Tesseract rejects images with a side above 32,767 pixels
MAX_PREVIEW_SIDE = 1_000


class PageText(NamedTuple):
    """The text lines of one page and the size of that page."""

    lines: list[TextLine]
    width: float
    height: float


class PageReader:
    """
    Reads the pages of one open document, parsing each text layer only once.

    Pages read ahead, for font analysis or the title, are kept until iter_pages()
    hands them out, so memory use does not grow with the length of the document.
    """

    def __init__(self, doc: pymupdf.Document, ocr_language: str) -> None:
        self._doc = doc
        self._ocr_language = ocr_language
        self._read_ahead: dict[int, PageText] = {}

    def __len__(self) -> int:
        return len(self._doc)

    def measure_fonts(self, max_pages: int) -> FontUsage:
        """Measure the font sizes in the text layer of the first pages."""
        usage = FontUsage(Counter(), Counter())
        for page_num in range(min(len(self), max_pages)):
            page = self._doc[page_num]
            blocks = _text_blocks(page)
            page_usage = measure_fonts(blocks)
            usage.chars.update(page_usage.chars)
            usage.blocks.update(page_usage.blocks)
            self._read_ahead[page_num] = _page_text(page, page_num, blocks)
        return usage

    def text_layer(self, page_num: int) -> PageText:
        """Return a page's own text, which is empty for scanned pages."""
        if page_num not in self._read_ahead:
            page = self._doc[page_num]
            self._read_ahead[page_num] = _page_text(page, page_num, _text_blocks(page))
        return self._read_ahead[page_num]

    def iter_pages(self) -> Iterator[PageText]:
        """Yield every page once, recognizing the text of scanned pages."""
        for page_num in range(len(self)):
            page_text = self.text_layer(page_num)
            del self._read_ahead[page_num]
            if not page_text.lines:
                page_text = self._recognize(page_num)
            yield page_text

    def _recognize(self, page_num: int) -> PageText:
        """Read a page with OCR, reporting failures in actionable terms."""
        page = self._doc[page_num]
        if _is_blank(page):
            return _page_text(page, page_num, [])
        try:
            textpage = page.get_textpage_ocr(language=self._ocr_language, dpi=ocr_dpi(page.rect))
        except RuntimeError as exc:
            raise PDFProcessingError(
                f"OCR failed on page {page_num + 1} using language '{self._ocr_language}'. "
                "Ensure Tesseract and the requested language packs are installed."
            ) from exc
        return _page_text(page, page_num, page.get_text("dict", textpage=textpage)["blocks"])


def ocr_dpi(page_size: pymupdf.Rect) -> int:
    """Return the OCR resolution for a page, reduced where the image would become too large."""
    by_area = 72 * math.sqrt(MAX_OCR_PIXELS / (page_size.width * page_size.height))
    by_side = 72 * MAX_OCR_SIDE / max(page_size.width, page_size.height)
    return max(MIN_OCR_DPI, int(min(OCR_DPI, by_area, by_side)))


def _is_blank(page: pymupdf.Page) -> bool:
    """Return whether a page shows a single color, so there is nothing to recognize."""
    dpi = 72 * MAX_PREVIEW_SIDE / max(page.rect.width, page.rect.height)
    return bool(page.get_pixmap(dpi=max(1, int(min(72, dpi)))).color_count() == 1)


def _text_blocks(page: pymupdf.Page) -> list[dict[str, Any]]:
    """Return the blocks of a page's text layer."""
    blocks: list[dict[str, Any]] = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]
    return blocks


def _page_text(page: pymupdf.Page, page_num: int, blocks: list[dict[str, Any]]) -> PageText:
    return PageText(list(parse_lines(page_num, blocks)), page.rect.width, page.rect.height)
