"""
Text lines, the unit that layout, heading and paragraph detection work on.
"""

from collections.abc import Iterable, Iterator, Sequence
from typing import Any, NamedTuple

import pymupdf

BOLD_LINE_RATIO = 0.8
PARAGRAPH_GAP_RATIO = 0.8
SOFT_HYPHEN = "\u00ad"


class TextLine(NamedTuple):
    """One printed line of text and where it sits on its page."""

    page: int
    text: str
    font_size: float
    left: float = 0.0
    top: float = 0.0
    right: float = 0.0
    bottom: float = 0.0
    bold_ratio: float = 0.0
    flow: int = 0  # lines of one column or full-width block share a flow
    column_right: float = 0.0  # right edge of the text around the line

    @property
    def is_bold(self) -> bool:
        """Return whether the line is predominantly bold."""
        return self.bold_ratio >= BOLD_LINE_RATIO


def parse_lines(page_num: int, blocks: Iterable[dict[str, Any]]) -> Iterator[TextLine]:
    """Convert PyMuPDF text blocks into lines, skipping those without visible text."""
    for block in blocks:
        for line in block.get("lines", ()):
            spans = line["spans"]
            visible = [span for span in spans if span["text"].strip()]
            if visible:
                yield _merge_spans(page_num, spans, visible)


def _merge_spans(page_num: int, spans: list[dict[str, Any]], visible: list[dict[str, Any]]) -> TextLine:
    """Combine the spans of one line; blank spans add their text but not their size."""
    lefts, tops, rights, bottoms = zip(*[span["bbox"] for span in visible], strict=True)
    total_chars = bold_chars = 0
    for span in visible:
        char_count = len(span["text"].strip())
        total_chars += char_count
        if span["flags"] & pymupdf.TEXT_FONT_BOLD:
            bold_chars += char_count
    return TextLine(
        page=page_num,
        text="".join([span["text"] for span in spans]).strip(),
        font_size=round(max([span["size"] for span in visible]), 1),
        left=min(lefts),
        top=min(tops),
        right=max(rights),
        bottom=max(bottoms),
        bold_ratio=bold_chars / total_chars,
    )


def starts_new_paragraph(previous: TextLine, line: TextLine) -> bool:
    """Return whether a line begins a new page, flow, or visual paragraph."""
    if line.page != previous.page or line.flow != previous.flow:
        return True
    return line.top - previous.bottom > line.font_size * PARAGRAPH_GAP_RATIO


def join_lines(lines: Sequence[TextLine]) -> str:
    """Join lines into running text, closing words split at a soft hyphen."""
    parts = [line.text[:-1] if line.text.endswith(SOFT_HYPHEN) else f"{line.text} " for line in lines[:-1]]
    return "".join([*parts, lines[-1].text])
