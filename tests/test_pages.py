"""Tests for reading pages, OCR of scanned pages and memory-bounded iteration."""

from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from pdf_2_json_extractor import Config, PDFStructureExtractor
from pdf_2_json_extractor.exceptions import PDFProcessingError
from pdf_2_json_extractor.pages import PageReader, ocr_dpi


def _blocks(text: str) -> list[dict]:
    span = {"text": text, "size": 12.0, "flags": 0, "bbox": (50.0, 100.0, 200.0, 112.0)}
    return [{"lines": [{"spans": [span]}]}]


class FakePage:
    """A page with native text, or one whose text is only visible to OCR."""

    rect = fitz.Rect(0, 0, 600, 800)

    def __init__(self, native_text: str | None, ocr_text: str = "OCR text") -> None:
        self.native_text = native_text
        self.ocr_text = ocr_text
        self.ocr_languages: list[str] = []
        self.textpage = object()

    def get_text(self, output: str, textpage: object | None = None, **kwargs: object) -> dict:
        assert output == "dict"
        if textpage is self.textpage:
            return {"blocks": _blocks(self.ocr_text)}
        return {"blocks": _blocks(self.native_text) if self.native_text else []}

    def get_pixmap(self, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(color_count=lambda: 2)

    def get_textpage_ocr(self, language: str, dpi: int) -> object:
        self.ocr_languages.append(language)
        return self.textpage


class FailingPage(FakePage):
    """A scanned page whose OCR language is not installed."""

    def get_textpage_ocr(self, language: str, dpi: int) -> object:
        raise RuntimeError("language data not found")


def _read(pages: list[FakePage], language: str = "eng") -> list[str]:
    """Return the text of every line on every page."""
    reader = PageReader(pages, language)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    return [line.text for page in reader.iter_pages() for line in page.lines]


def test_uses_ocr_for_scanned_pdf(scanned_pdf_path: Path):
    """Scanned image-only PDFs should still produce extracted content."""
    result = PDFStructureExtractor().extract_text_with_structure(scanned_pdf_path)

    paragraphs = [paragraph.casefold() for paragraph in result["sections"][0]["paragraphs"]]
    assert paragraphs == ["scanned ocr test heading", "this is body text for ocr fallback."]


def test_ocr_language_is_forwarded():
    """Configured Tesseract language expressions should pass through unchanged."""
    page = FakePage(native_text=None)

    assert _read([page], "eng+fra") == ["OCR text"]
    assert page.ocr_languages == ["eng+fra"]


def test_uses_ocr_only_for_pages_without_native_text():
    """Mixed documents should retain native text and OCR scanned pages."""
    native_page = FakePage(native_text="Native text")
    scanned_page = FakePage(native_text=None, ocr_text="Scanned text")

    assert _read([native_page, scanned_page]) == ["Native text", "Scanned text"]
    assert native_page.ocr_languages == []
    assert scanned_page.ocr_languages == ["eng"]


def test_reports_ocr_language_failures():
    """Unavailable language packs should produce an actionable package error."""
    with pytest.raises(PDFProcessingError, match=r"page 2.*fra"):
        _read([FakePage(native_text="Native text"), FailingPage(native_text=None)], "fra")


@pytest.mark.parametrize(
    ("width", "height", "expected"),
    [(595, 842, 300), (842, 1191, 300), (2480, 3508, 122), (7200, 7200, 72), (200, 14400, 160)],
    ids=["A4", "A3", "scan-at-1pt-per-pixel", "poster", "receipt"],
)
def test_ocr_resolution_is_bounded_on_large_pages(width: int, height: int, expected: int):
    """Large pages must stay within Tesseract's limits and a sane amount of memory."""
    assert ocr_dpi(fitz.Rect(0, 0, width, height)) == expected


def test_pages_are_released_once_they_are_read():
    """Only pages read ahead for font analysis may be held in memory."""
    pages = [FakePage(native_text=f"Page {number}") for number in range(6)]
    reader = PageReader(pages, "eng")  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    reader.measure_fonts(max_pages=3)
    held_after_analysis = len(reader._read_ahead)
    held_while_reading = [len(reader._read_ahead) for _ in reader.iter_pages()]

    assert held_after_analysis == 3
    assert held_while_reading == [2, 1, 0, 0, 0, 0]


def test_configured_language_reaches_the_reader(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The extractor should pass its own configuration on to OCR."""
    languages: list[str] = []

    def record(page: fitz.Page, language: str, dpi: int) -> None:
        languages.append(language)
        raise RuntimeError("stop here")

    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", record)
    doc = fitz.open()
    page = doc.new_page()
    page.draw_circle((200, 200), 50)
    doc.save(tmp_path / "drawing.pdf")
    doc.close()

    with pytest.raises(PDFProcessingError, match="deu"):
        PDFStructureExtractor(Config(OCR_LANGUAGE="deu")).extract_text_with_structure(tmp_path / "drawing.pdf")

    assert languages == ["deu"]
