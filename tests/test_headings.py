"""Tests for heading detection."""

import pymupdf as fitz
import pytest

from pdf_2_json_extractor import Config, PDFStructureExtractor
from pdf_2_json_extractor.headings import rank_heading_sizes
from pdf_2_json_extractor.lines import TextLine, parse_lines


def _span(text: str, size: float = 12.0, flags: int = 0) -> dict:
    return {"text": text, "size": size, "flags": flags, "bbox": (50.0, 100.0, 130.0, 112.0)}


class TestLineParsing:
    """Test the conversion of PyMuPDF spans into lines."""

    def test_joins_spans_and_keeps_blank_ones(self):
        """Blank spans carry the spaces between words but not the line's size."""
        spans = [_span("Structured"), _span(" ", size=40.0), _span("PDF Title", size=12.04)]

        (line,) = parse_lines(3, [{"lines": [{"spans": spans}]}])

        assert (line.page, line.text, line.font_size) == (3, "Structured PDF Title", 12.0)

    def test_skips_invisible_lines_and_image_blocks(self):
        """Lines without visible text and blocks without lines should be ignored."""
        assert list(parse_lines(0, [{"lines": [{"spans": [_span("  ")]}, {"spans": []}]}, {"image": b""}])) == []

    def test_bold_flags_are_retained(self):
        """PyMuPDF span flags should be reflected in the line style."""
        spans = [_span("Bold heading", flags=fitz.TEXT_FONT_BOLD)]

        (line,) = parse_lines(0, [{"lines": [{"spans": spans}]}])

        assert line.is_bold is True
        assert line.bold_ratio == 1.0


class TestHeadingSizes:
    """Test the ranking of font sizes into heading levels."""

    def test_ranks_sizes_above_the_dominant_one(self):
        """The most used size is body text; larger ones are headings by size."""
        assert rank_heading_sizes({12.0: 900, 18.0: 20, 9.0: 300, 14.0: 40}, 0.001, 6) == {18.0: "H1", 14.0: "H2"}

    def test_ignores_rare_sizes_and_caps_levels(self):
        """Rare sizes are noise, and deep levels share the last allowed one."""
        chars = {10.0: 9000, 40.0: 2, 20.0: 50, 18.0: 50, 16.0: 50}

        assert rank_heading_sizes(chars, 0.001, 2) == {20.0: "H1", 18.0: "H2", 16.0: "H2"}

    def test_document_without_text_has_no_headings(self):
        """Scanned documents have no font sizes to rank."""
        assert rank_heading_sizes({}, 0.001, 6) == {}

    def test_classifies_lines_by_size(self):
        """Known heading sizes should return their level and body text None."""
        extractor = PDFStructureExtractor()
        levels = {18.0: "H1", 16.0: "H2"}

        assert [extractor._classify_line(TextLine(0, "x", size), levels) for size in (18.0, 16.0, 12.0)] == [
            "H1",
            "H2",
            None,
        ]


class TestBoldHeadingSignal:
    """Test opt-in font-weight heading classification."""

    PREVIOUS = TextLine(0, "before", 12.0, top=70.0, bottom=82.0)

    @staticmethod
    def _line(text: str = "Overview", bold_ratio: float = 1.0, page: int = 0) -> TextLine:
        return TextLine(page, text, 12.0, top=100.0, bottom=112.0, bold_ratio=bold_ratio)

    @staticmethod
    def _extractor(max_levels: int = 6) -> PDFStructureExtractor:
        return PDFStructureExtractor(Config(USE_BOLD_AS_HEADING_SIGNAL=True, MAX_HEADING_LEVELS=max_levels))

    def test_bold_body_text_promoted_when_enabled(self):
        """A short separated bold line should become the next heading level."""
        assert self._extractor()._classify_line(self._line(), {18.0: "H1"}, self.PREVIOUS) == "H2"
        assert self._extractor(max_levels=1)._classify_line(self._line(), {18.0: "H1"}, self.PREVIOUS) == "H1"

    def test_bold_body_text_unchanged_when_disabled(self):
        """Bold body-sized text should remain content by default."""
        assert PDFStructureExtractor()._classify_line(self._line(), {18.0: "H1"}, self.PREVIOUS) is None

    @pytest.mark.parametrize(
        "line",
        [
            _line("This is a long bold sentence that should remain ordinary content because it reads like prose"),
            _line("one two three four five six seven eight nine ten 11 12 13"),
            _line("Ends like a sentence."),
            _line("Partly bold", bold_ratio=0.5),
        ],
    )
    def test_prose_is_not_promoted(self, line: TextLine):
        """Bold paragraphs and lead-ins should not be mistaken for headings."""
        assert self._extractor()._classify_line(line, {}, self.PREVIOUS) is None

    def test_needs_a_visual_gap(self):
        """The first bold line in another column still needs space above it."""
        close = TextLine(0, "before", 12.0, top=100.0, bottom=112.0, flow=1)

        assert self._extractor()._classify_line(self._line(), {}, close) is None
        assert self._extractor()._classify_line(self._line(page=1), {}, close) == "H1"
