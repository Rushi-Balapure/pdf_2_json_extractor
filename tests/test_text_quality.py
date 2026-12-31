"""Tests of the extracted text itself, not only the shape of the output."""

import difflib
import shutil
from pathlib import Path

import pymupdf as fitz
import pytest

from pdf_2_json_extractor import Config, PDFStructureExtractor, extract_pdf_to_dict
from pdf_2_json_extractor.exceptions import ConfigError


def _all_text(result: dict) -> str:
    """Flatten titles and paragraphs into one string in output order."""
    parts: list[str] = []
    for section in result["sections"]:
        parts.extend([section["title"] or "", *section["paragraphs"]])
    return " ".join(parts)


def _save(doc: fitz.Document, path: Path) -> Path:
    doc.save(path)
    doc.close()
    return path


class TestWordSpacing:
    """Spaces must survive however the PDF stores them."""

    def test_spaces_stored_as_separate_spans_are_kept(self, real_pdf_path: Path):
        """Typesetters often emit each space as its own span."""
        text = _all_text(extract_pdf_to_dict(real_pdf_path))

        assert "The Portable Document Format (PDF) is the most commonly used file format" in text
        assert "ThePortableDocumentFormat" not in text


class TestPagesWithoutText:
    """Pages without a text layer."""

    def test_blank_page_does_not_need_tesseract(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """An empty page has nothing to recognize, so it must not fail the document."""

        def unavailable(page, *args, **kwargs):
            raise RuntimeError("Tesseract is not installed")

        monkeypatch.setattr(fitz.Page, "get_textpage_ocr", unavailable)
        doc = fitz.open()
        doc.new_page().insert_text((72, 72), "Hello world")
        doc.new_page()
        white = doc.new_page()
        white.draw_rect(white.rect, color=(1, 1, 1), fill=(1, 1, 1))

        result = extract_pdf_to_dict(_save(doc, tmp_path / "blank_pages.pdf"))

        assert _all_text(result).strip() == "Hello world"

    @pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is required for OCR")
    def test_scanned_body_text_is_read_accurately(self, tmp_path: Path):
        """OCR must run at a resolution that can resolve ordinary 10 pt text."""
        expected = "Invoices numbered 4821 and 9037 were paid by the engineers on 12 March without delay. " * 4
        source = fitz.open()
        page = source.new_page()
        page.insert_textbox(fitz.Rect(60, 60, 540, 700), expected, fontsize=10)
        scan = fitz.open()
        scan_page = scan.new_page()
        scan_page.insert_image(scan_page.rect, pixmap=page.get_pixmap(dpi=300))

        text = _all_text(extract_pdf_to_dict(_save(scan, tmp_path / "scan.pdf")))

        assert difflib.SequenceMatcher(None, text.strip(), expected.strip(), autojunk=False).ratio() > 0.95


class TestDocumentIsolation:
    """Results must only ever come from the document that was passed in."""

    def test_font_analysis_of_successive_documents(self):
        """Python may reuse a closed document's id for the next one."""
        extractor = PDFStructureExtractor()
        for index in range(20):
            doc = fitz.open()
            doc.new_page().insert_text((72, 72), "x" * (index + 1), fontsize=10 + index)

            histogram, _ = extractor.analyze_font_sizes(doc)
            doc.close()
            del doc

            assert dict(histogram) == {10.0 + index: index + 1}


class TestBooleanEnvironment:
    """Boolean settings should be validated like numeric ones."""

    @pytest.mark.parametrize(
        ("raw", "expected"), [("true", True), (" YES ", True), ("1", True), ("off", False), ("0", False), ("", False)]
    )
    def test_accepted_spellings(self, monkeypatch: pytest.MonkeyPatch, raw: str, expected: bool):
        """Common spellings should work regardless of case and padding."""
        monkeypatch.setenv("PDF_TO_JSON_DETECT_COLUMNS", raw)

        assert Config().DETECT_COLUMNS is expected

    def test_misspelled_value_names_the_variable(self, monkeypatch: pytest.MonkeyPatch):
        """A typo must not silently switch a feature off."""
        monkeypatch.setenv("PDF_TO_JSON_DETECT_COLUMNS", "ture")

        with pytest.raises(ConfigError, match="PDF_TO_JSON_DETECT_COLUMNS"):
            Config()


class TestHeadings:
    """Headings and titles as a reader would name them."""

    def test_sample_paper_outline(self, real_pdf_path: Path):
        """The outline should hold whole headings and no running text."""
        result = extract_pdf_to_dict(real_pdf_path)
        outline = [section["title"] for section in result["sections"] if section["level"].startswith("H")]

        assert result["title"] == "Layout-aware text extraction from full-text PDF of scientific articles"
        assert outline[0] == result["title"]
        assert outline[2:] == [
            "Abstract",
            "Background and motivation",
            "Implementation",
            "Results",
            "Discussion",
            "Related work",
            "Conclusion & future work",
            "Software verification",
            "Availability and requirements",
            "Endnotes",
            "Additional files",
        ]

    def test_prose_slightly_larger_than_body_text_stays_a_paragraph(self, real_pdf_path: Path):
        """An abstract set 2% larger than the body is still running text."""
        sections = extract_pdf_to_dict(real_pdf_path)["sections"]
        abstract = next(section for section in sections if section["title"] == "Abstract")

        text = " ".join(abstract["paragraphs"])
        assert text.startswith("Background: The Portable Document Format (PDF) is the most commonly used")
        assert "for use in text mining applications. Results: Our paper describes" in text
        assert text.endswith("available at http://code.google.com/p/lapdftext/.")
