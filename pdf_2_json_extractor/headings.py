"""
Heading detection from font sizes, font weight and spacing.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

from .lines import TextLine, starts_new_paragraph

MAX_BOLD_HEADING_CHARS = 80
MAX_BOLD_HEADING_WORDS = 12
HEADING_GAP_RATIO = 0.5
FULL_LINE_RATIO = 0.9  # wrapped lines end about this close to the right edge of their column
SECTION_NUMBER = re.compile(r"\d{1,2}(\.\d{1,2})*\.?\s")
MAX_HEADING_BLOCK_CHARS = 200  # sizes with longer text blocks on average are running text


class FontUsage(NamedTuple):
    """How many characters, and how many text blocks, use each font size."""

    chars: Counter[float]
    blocks: Counter[float]


def measure_fonts(blocks: Iterable[dict[str, Any]]) -> FontUsage:
    """Measure the font sizes of visible text."""
    usage = FontUsage(Counter(), Counter())
    for block in blocks:
        block_chars: Counter[float] = Counter()
        for line in block.get("lines", ()):
            for span in line["spans"]:
                if span["text"].strip():
                    block_chars[round(span["size"], 1)] += len(span["text"])
        usage.chars.update(block_chars)
        usage.blocks.update(block_chars.keys())
    return usage


def rank_heading_sizes(usage: FontUsage, min_frequency: float, max_levels: int) -> dict[float, str]:
    """Map font sizes above the dominant one to heading levels, largest first."""
    if not usage.chars:
        return {}
    body_size = max(usage.chars, key=usage.chars.__getitem__)
    min_chars = usage.chars.total() * min_frequency
    sizes = [
        size
        for size, chars in usage.chars.items()
        if size > body_size and chars > min_chars and chars <= MAX_HEADING_BLOCK_CHARS * usage.blocks[size]
    ]
    return {size: f"H{min(rank, max_levels)}" for rank, size in enumerate(sorted(sizes, reverse=True), start=1)}


def continues_heading(previous: TextLine, line: TextLine) -> bool:
    """Return whether a heading line is the wrapped remainder of the one above it."""
    if line.font_size != previous.font_size or starts_new_paragraph(previous, line):
        return False
    next_word = len(line.text.split(maxsplit=1)[0]) + 1
    next_word_width = (line.right - line.left) * next_word / len(line.text)
    if previous.right + next_word_width < previous.column_right * FULL_LINE_RATIO:
        return False  # The next word would have fitted, so the line was ended on purpose.
    return not (SECTION_NUMBER.match(previous.text) and SECTION_NUMBER.match(line.text))


def is_bold_heading(line: TextLine, previous: TextLine | None) -> bool:
    """Return whether a bold, body-sized line reads and sits like a heading."""
    if not line.is_bold or line.text.endswith((".", ",", ";")):
        return False
    words = line.text.split()
    if len(words) > MAX_BOLD_HEADING_WORDS or len(" ".join(words)) > MAX_BOLD_HEADING_CHARS:
        return False
    if previous is None or line.page != previous.page:
        return True
    return line.top - previous.bottom >= line.font_size * HEADING_GAP_RATIO


def next_heading_level(heading_levels: Mapping[float, str], max_levels: int) -> str:
    """Return the level directly below the deepest one used by font sizes."""
    deepest = max((int(level[1:]) for level in heading_levels.values()), default=0)
    return f"H{min(deepest + 1, max_levels)}"
