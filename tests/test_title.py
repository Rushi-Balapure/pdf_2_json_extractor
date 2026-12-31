"""Tests for title detection."""

import pytest

from pdf_2_json_extractor.lines import TextLine
from pdf_2_json_extractor.title import metadata_title, visual_title

BODY = "A long body sentence extending across nearly the full available page width."


def _line(text: str, size: float, left: float, top: float, right: float) -> TextLine:
    return TextLine(0, text, size, left, top, right, top + size * 1.2, column_right=420)


def test_uses_metadata_title_with_normalized_spaces():
    """Valid PDF metadata should be used as the title."""
    assert metadata_title({"title": "  My  Real\nTitle "}) == "My Real Title"


@pytest.mark.parametrize("title", ["", "Untitled", "untitled document", "Microsoft Word - report.docx", None])
def test_ignores_placeholder_metadata(title: str | None):
    """Titles written by authoring tools say nothing about the document."""
    assert metadata_title({"title": title}) is None  # type: ignore[dict-item]
    assert metadata_title(None) is None


def test_ignores_margin_numeral():
    """A large decorative numeral should not replace a plausible title."""
    lines = [_line("7", 36, 20, 10, 40), _line("A Practical PDF Title", 24, 72, 100, 320)]

    assert visual_title(lines, 600, 800) == "A Practical PDF Title"


@pytest.mark.parametrize("size", [14, 13])
def test_font_size_outweighs_wide_body_text(size: float):
    """Even a modestly larger title font should remain the primary signal."""
    lines = [_line("Short Title", size, 72, 80, 150), _line(BODY, 12, 50, 130, 550)]

    assert visual_title(lines, 600, 800) == "Short Title"


def test_top_edge_text_can_be_a_title():
    """Title text near the page top should remain eligible."""
    lines = [_line("Top Edge Title", 20, 72, 2, 210), _line("Ordinary body content", 12, 72, 90, 200)]

    assert visual_title(lines, 600, 800) == "Top Edge Title"


def test_joins_a_title_that_wraps():
    """All lines of a wrapped title should be returned, and nothing else of that size."""
    lines = [
        _line("Journal", 20, 72, 20, 150),
        _line("A long title that needs", 20, 72, 100, 400),
        _line("more than one line", 20, 72, 126, 300),
        _line("Body", 12, 72, 160, 300),
    ]

    assert visual_title(lines, 600, 800) == "A long title that needs more than one line"


def test_does_not_join_lines_when_nothing_stands_out():
    """With a single font size there is no title to complete, only text."""
    lines = [_line("First line of the letter", 12, 72, 100, 300), _line("second line", 12, 72, 114, 200)]

    assert visual_title(lines, 600, 800) == "First line of the letter"


def test_page_without_text_is_untitled():
    """The fallback title should be stable."""
    assert visual_title([], 600, 800) == "Untitled Document"
