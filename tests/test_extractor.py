"""
End-to-end tests for PDFStructureExtractor.

Real PDFs, real extraction, real results.
"""

from pathlib import Path
from types import MappingProxyType

import pymupdf as fitz
import pytest

from pdf_2_json_extractor.config import Config
from pdf_2_json_extractor.exceptions import InvalidPDFError, PDFFileNotFoundError, PDFProcessingError
from pdf_2_json_extractor.extractor import PDFStructureExtractor
from pdf_2_json_extractor.lines import TextLine


class TestPDFStructureExtractorInit:
    """Test extractor initialization."""

    def test_init_with_default_config(self):
        """Extractor should work with default config."""
        extractor = PDFStructureExtractor()
        assert extractor.config is not None
        assert isinstance(extractor.config, Config)

    def test_init_with_custom_config(self):
        """Extractor should accept custom config."""
        custom_config = Config()
        custom_config.MAX_PAGES_FOR_FONT_ANALYSIS = 5
        extractor = PDFStructureExtractor(custom_config)
        assert extractor.config.MAX_PAGES_FOR_FONT_ANALYSIS == 5


class TestExtractTextWithStructure:
    """E2E tests for the main extraction method."""

    def test_extracts_real_pdf(self, real_pdf_path: Path):
        """Extract a real PDF and verify the structure."""
        extractor = PDFStructureExtractor()
        result = extractor.extract_text_with_structure(str(real_pdf_path))

        # Verify complete output structure
        assert "title" in result
        assert "sections" in result
        assert "font_histogram" in result
        assert "heading_levels" in result
        assert "stats" in result

        # Verify we got actual content
        assert len(result["sections"]) > 0
        assert result["stats"]["page_count"] > 0
        assert result["stats"]["processing_time"] > 0
        assert dict(extractor.font_size_histogram) == {
            float(size): count for size, count in result["font_histogram"].items()
        }
        assert extractor.heading_levels == {
            float(size): level for size, level in result["heading_levels"].items()
        }

    def test_page_traceability_is_disabled_by_default(self, real_pdf_path: Path):
        """Default output should preserve paragraph strings and section shape."""
        result = PDFStructureExtractor().extract_text_with_structure(str(real_pdf_path))

        paragraphs = [paragraph for section in result["sections"] for paragraph in section["paragraphs"]]
        assert paragraphs
        assert all(isinstance(paragraph, str) for paragraph in paragraphs)
        assert all("page" not in section for section in result["sections"])

    def test_page_traceability_uses_one_based_source_pages(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """Enabled output should track heading and paragraph source pages."""
        pdf_path = tmp_path / "traceable.pdf"
        doc = fitz.open()
        doc.new_page()
        doc.new_page()
        doc.save(pdf_path)
        doc.close()

        config = Config()
        config.INCLUDE_PAGE_NUMBERS = True
        extractor = PDFStructureExtractor(config)
        lines = [
            TextLine(0, "First", 20.0, top=50.0, bottom=70.0),
            TextLine(0, "Page one body", 12.0, top=90.0, bottom=102.0),
            TextLine(1, "Page two body", 12.0, top=50.0, bottom=62.0),
            TextLine(1, "Second", 20.0, top=90.0, bottom=110.0),
            TextLine(1, "More page two body", 12.0, top=130.0, bottom=142.0),
        ]
        monkeypatch.setattr(extractor, "_analyze_fonts", lambda reader: ({12.0: 26}, {20.0: "H1"}))
        monkeypatch.setattr(extractor, "_iter_lines", lambda reader: iter(lines))

        result = extractor.extract_text_with_structure(str(pdf_path))

        assert [section["page"] for section in result["sections"]] == [1, 2]
        assert [section["paragraphs"] for section in result["sections"]] == [
            [
                {"text": "Page one body", "page": 1},
                {"text": "Page two body", "page": 2},
            ],
            [{"text": "More page two body", "page": 2}],
        ]
        assert result["stats"]["num_paragraphs"] == 3

    def test_file_not_found(self, nonexistent_pdf_path: Path):
        """Should raise PDFFileNotFoundError for missing files."""
        extractor = PDFStructureExtractor()
        with pytest.raises(PDFFileNotFoundError):
            extractor.extract_text_with_structure(str(nonexistent_pdf_path))

    def test_invalid_pdf(self, invalid_pdf_path: Path):
        """Should raise InvalidPDFError for garbage files."""
        extractor = PDFStructureExtractor()
        with pytest.raises(InvalidPDFError):
            extractor.extract_text_with_structure(str(invalid_pdf_path))

    def test_empty_file(self, empty_file_pdf_path: Path):
        """Should raise InvalidPDFError for empty files."""
        extractor = PDFStructureExtractor()
        with pytest.raises(InvalidPDFError):
            extractor.extract_text_with_structure(str(empty_file_pdf_path))

    def test_empty_document_stays_invalid_pdf_error(self, tmp_path: Path):
        """A valid PDF with no pages should stay InvalidPDFError."""
        pdf_path = tmp_path / "zero_pages.pdf"
        pdf_path.write_bytes(
            b"%PDF-1.4\n"
            b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
            b"2 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\n"
            b"xref\n0 3\n0000000000 65535 f \n0000000009 00000 n \n0000000062 00000 n \n"
            b"trailer\n<< /Size 3 /Root 1 0 R >>\nstartxref\n116\n%%EOF\n"
        )

        extractor = PDFStructureExtractor()
        with pytest.raises(InvalidPDFError, match="empty"):
            extractor.extract_text_with_structure(str(pdf_path))

    def test_encrypted_pdf_requires_password(self, tmp_path: Path):
        """Password-protected PDFs should fail with a password-aware processing error."""
        pdf_path = tmp_path / "locked.pdf"
        doc = fitz.open()
        doc.new_page()
        doc.save(pdf_path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret")  # ty: ignore[unresolved-attribute]
        doc.close()

        extractor = PDFStructureExtractor()
        with pytest.raises(PDFProcessingError, match="password"):
            extractor.extract_text_with_structure(str(pdf_path))


class TestStreamingExtraction:
    """Test incremental section assembly and PDF resource cleanup."""

    @staticmethod
    def _line(page: int, text: str, size: float, top: float, flow: int = 0) -> TextLine:
        return TextLine(page, text, size, top=top, bottom=top + size, flow=flow)

    def test_section_assembly_preserves_grouping_and_pages(self):
        """Streaming assembly should preserve heading, gap, flow, and page boundaries."""
        config = Config()
        config.INCLUDE_PAGE_NUMBERS = True
        extractor = PDFStructureExtractor(config)
        lines = [
            self._line(0, "First", 20.0, 40.0),
            self._line(0, "Body one", 12.0, 80.0),
            self._line(0, "continues", 12.0, 94.0),
            self._line(0, "New paragraph", 12.0, 130.0),
            self._line(1, "Next page", 12.0, 40.0),
            self._line(1, "Second", 20.0, 80.0),
            self._line(1, "Other flow", 12.0, 120.0, flow=1),
        ]

        sections = extractor._build_sections(iter(lines), {20.0: "H1"})

        assert sections == [
            {
                "level": "H1",
                "title": "First",
                "page": 1,
                "paragraphs": [
                    {"text": "Body one continues", "page": 1},
                    {"text": "New paragraph", "page": 1},
                    {"text": "Next page", "page": 2},
                ],
            },
            {
                "level": "H1",
                "title": "Second",
                "page": 2,
                "paragraphs": [{"text": "Other flow", "page": 2}],
            },
        ]

    def test_lines_are_classified_before_generator_advances(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """Extraction should not materialize the complete line generator first."""
        pdf_path = tmp_path / "stream.pdf"
        doc = fitz.open()
        doc.new_page()
        doc.save(pdf_path)
        doc.close()
        extractor = PDFStructureExtractor()
        classified = False
        original_classify = extractor._classify_line

        def observed_lines(reader):
            yield self._line(0, "Heading", 20.0, 40.0)
            assert classified
            yield self._line(0, "Body", 12.0, 80.0)

        def observed_classify(line, levels, previous_line=None):
            nonlocal classified
            classified = True
            return original_classify(line, levels, previous_line)

        monkeypatch.setattr(extractor, "_analyze_fonts", lambda reader: ({12.0: 4}, {20.0: "H1"}))
        monkeypatch.setattr(extractor, "_iter_lines", observed_lines)
        monkeypatch.setattr(extractor, "_classify_line", observed_classify)

        result = extractor.extract_text_with_structure(str(pdf_path))

        assert result["sections"][0]["title"] == "Heading"

    def test_exception_path_exits_document_context(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """The opened document context should exit when line extraction fails."""

        class ContextDocument:
            exited = False
            needs_pass = False
            metadata = MappingProxyType({"title": "Context"})

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                self.exited = True

            def __len__(self):
                return 1

        document = ContextDocument()
        pdf_path = tmp_path / "context.pdf"
        pdf_path.touch()
        extractor = PDFStructureExtractor()

        def failing_lines(reader):
            raise RuntimeError("line failure")
            yield

        monkeypatch.setattr(fitz, "open", lambda path: document)
        monkeypatch.setattr(extractor, "_analyze_fonts", lambda reader: ({}, {}))
        monkeypatch.setattr(extractor, "_iter_lines", failing_lines)

        with pytest.raises(PDFProcessingError, match="line failure"):
            extractor.extract_text_with_structure(str(pdf_path))

        assert document.exited is True

    def test_native_text_dict_is_parsed_once_per_page(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        """Font analysis, title scoring, and line iteration should share one page parse."""
        pdf_path = tmp_path / "two_pages.pdf"
        doc = fitz.open()
        first = doc.new_page()
        first.insert_text((72, 72), "First Heading", fontsize=18)
        first.insert_text((72, 120), "First body text", fontsize=12)
        second = doc.new_page()
        second.insert_text((72, 72), "Second Heading", fontsize=18)
        second.insert_text((72, 120), "Second body text", fontsize=12)
        doc.save(pdf_path)
        doc.close()

        counts: dict[int, int] = {}
        original_get_text = fitz.Page.get_text

        def counted_get_text(page, *args, **kwargs):
            if args and args[0] == "dict" and "textpage" not in kwargs:
                counts[page.number] = counts.get(page.number, 0) + 1
            return original_get_text(page, *args, **kwargs)

        monkeypatch.setattr(fitz.Page, "get_text", counted_get_text)
        PDFStructureExtractor().extract_text_with_structure(str(pdf_path))

        assert counts == {0: 1, 1: 1}

    def test_reused_extractor_does_not_keep_another_document_pages(self, tmp_path: Path):
        """A prior font-analysis pass must not leak text into the next extract."""
        first_path = tmp_path / "first.pdf"
        second_path = tmp_path / "second.pdf"
        for path, text in ((first_path, "ALPHA UNIQUE"), (second_path, "BETA UNIQUE")):
            doc = fitz.open()
            page = doc.new_page()
            page.insert_text((72, 72), text, fontsize=14)
            doc.save(path)
            doc.close()

        extractor = PDFStructureExtractor()
        with fitz.open(first_path) as first_doc:
            extractor.analyze_font_sizes(first_doc)

        result = extractor.extract_text_with_structure(str(second_path))
        paragraphs = [paragraph for section in result["sections"] for paragraph in section["paragraphs"]]
        text = " ".join(str(paragraph) for paragraph in paragraphs)

        assert "BETA UNIQUE" in text
        assert "ALPHA UNIQUE" not in text


class TestParagraphGrouping:
    """Test how lines are joined into paragraphs."""

    @staticmethod
    def _paragraphs(*lines: TextLine) -> list:
        """Return the paragraphs built from body lines."""
        return [p for section in PDFStructureExtractor()._build_sections(lines, {}) for p in section["paragraphs"]]

    @staticmethod
    def _line(text: str, top: float, page: int = 0) -> TextLine:
        return TextLine(page, text, 12.0, top=top, bottom=top + 12)

    def test_groups_close_lines_together(self):
        """Lines close together should be grouped into one paragraph."""
        lines = [self._line("Line 1", 100), self._line("Line 2", 114), self._line("Line 3", 128)]

        assert self._paragraphs(*lines) == ["Line 1 Line 2 Line 3"]

    def test_splits_on_large_gaps(self):
        """Lines with large vertical gaps should be split into separate paragraphs."""
        lines = [self._line("One", 100), self._line("one", 114), self._line("Two", 200), self._line("two", 214)]

        assert self._paragraphs(*lines) == ["One one", "Two two"]

    def test_splits_at_page_boundaries(self):
        """Coordinate resets on a new page must not merge paragraphs."""
        assert self._paragraphs(self._line("Page one", 700), self._line("Page two", 72, page=1)) == [
            "Page one",
            "Page two",
        ]

    def test_handles_empty_input(self):
        """Empty input should return empty output."""
        assert PDFStructureExtractor()._build_sections([], {}) == []

    def test_joins_soft_hyphenated_line_breaks(self):
        """A soft hyphen should glue the next line without a space, but only at a line end."""
        assert self._paragraphs(self._line("hyphen\u00ad", 100), self._line("ation", 114)) == ["hyphenation"]
        assert self._paragraphs(self._line("a \u00ad b", 100), self._line("c\u00ad", 114)) == ["a \u00ad b c\u00ad"]

    def test_keeps_hard_hyphen_line_breaks(self):
        """A visible hyphen should stay a word break, not a join."""
        assert self._paragraphs(self._line("well-", 100), self._line("known", 114)) == ["well- known"]
