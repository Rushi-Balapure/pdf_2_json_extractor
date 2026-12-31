"""Tests for heading detection."""

from collections import Counter

import pymupdf as fitz
import pytest

from pdf_2_json_extractor import Config, PDFStructureExtractor
from pdf_2_json_extractor.headings import FontUsage, rank_heading_sizes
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

    @staticmethod
    def _rank(chars: dict[float, int], blocks: dict[float, int] | None = None, max_levels: int = 6) -> dict:
        """Rank sizes, by default with blocks as short as headings."""
        block_counts = blocks or {size: count // 20 + 1 for size, count in chars.items()}
        return rank_heading_sizes(FontUsage(Counter(chars), Counter(block_counts)), 0.001, max_levels)

    def test_ranks_sizes_above_the_dominant_one(self):
        """The most used size is body text; larger ones are headings by size."""
        assert self._rank({12.0: 900, 18.0: 20, 9.0: 300, 14.0: 40}) == {18.0: "H1", 14.0: "H2"}

    def test_ignores_rare_sizes_and_caps_levels(self):
        """Rare sizes are noise, and deep levels share the last allowed one."""
        chars = {10.0: 9000, 40.0: 2, 20.0: 50, 18.0: 50, 16.0: 50}

        assert self._rank(chars, max_levels=2) == {20.0: "H1", 18.0: "H2", 16.0: "H2"}

    def test_document_without_text_has_no_headings(self):
        """Scanned documents have no font sizes to rank."""
        assert self._rank({}) == {}

    def test_size_used_for_running_text_is_not_a_heading(self):
        """An abstract or quote in a larger size forms long blocks, headings do not."""
        chars = {10.0: 9000, 11.0: 1200, 14.0: 120}

        assert self._rank(chars, blocks={10.0: 20, 11.0: 2, 14.0: 6}) == {14.0: "H1"}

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


class TestWrappedHeadings:
    """Test headings that continue on the next line."""

    @staticmethod
    def _line(text: str, size: float, top: float, page: int = 0, flow: int = 0, right: float = 480.0) -> TextLine:
        """Place a line that by default nearly fills its column."""
        return TextLine(page, text, size, 50.0, top, right, top + size, flow=flow, column_right=500.0)

    def _titles(self, *lines: TextLine) -> list[str]:
        levels = {18.0: "H1", 14.0: "H2"}
        return [section["title"] for section in PDFStructureExtractor()._build_sections(lines, levels)]

    def test_wrapped_heading_is_one_section(self):
        """Lines of one heading should not become separate sections."""
        lines = [self._line("A heading that", 18.0, 100), self._line("wraps", 18.0, 122), self._line("Body", 10.0, 150)]

        assert self._titles(*lines) == ["A heading that wraps"]

    @pytest.mark.parametrize(
        "second",
        [
            _line("Other", 14.0, 122),
            _line("Other", 18.0, 160),
            _line("Other", 18.0, 122, page=1),
            _line("Other", 18.0, 122, flow=1),
        ],
        ids=["size", "gap", "page", "flow"],
    )
    def test_separate_headings_stay_separate(self, second: TextLine):
        """A new size, gap, page or column starts a new heading."""
        assert self._titles(self._line("One", 18.0, 100), second) == ["One", "Other"]

    def test_numbered_headings_stay_separate(self):
        """A section number starts a new heading even right below another one."""
        lines = [self._line("2 Methods", 18.0, 100), self._line("2.1 Data", 18.0, 122), self._line("and tools", 18.0, 144)]

        assert self._titles(*lines) == ["2 Methods", "2.1 Data and tools"]

    def test_number_inside_a_wrapped_heading_does_not_split_it(self):
        """Only a heading that is itself numbered is followed by a numbered one."""
        lines = [self._line("Results of phases", 18.0, 100), self._line("2 and 3", 18.0, 122)]

        assert self._titles(*lines) == ["Results of phases 2 and 3"]

    @pytest.mark.parametrize("texts", [("Appendix A", "Appendix B"), ("IV. Methods", "V. Results"), ("Item", "Item")])
    def test_short_headings_stay_separate(self, texts: tuple[str, str]):
        """A line that had room for the next word was not wrapped."""
        lines = [self._line(text, 18.0, 100 + 22 * index, right=150) for index, text in enumerate(texts)]

        assert self._titles(*lines) == list(texts)

    def test_heading_after_body_text_is_separate(self):
        """Only directly consecutive heading lines belong together."""
        lines = [self._line("One", 18.0, 100), self._line("Body", 10.0, 120), self._line("Two", 18.0, 132)]

        assert self._titles(*lines) == ["One", "Two"]
