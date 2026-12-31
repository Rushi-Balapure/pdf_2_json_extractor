"""
Heading detection from font sizes, font weight and spacing.
"""

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from .lines import TextLine

MAX_BOLD_HEADING_CHARS = 80
MAX_BOLD_HEADING_WORDS = 12
HEADING_GAP_RATIO = 0.5


def count_font_sizes(blocks: Iterable[dict[str, Any]]) -> Counter[float]:
    """Count the characters set in each font size."""
    counts: Counter[float] = Counter()
    for block in blocks:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                if span["text"].strip():
                    counts[round(span["size"], 1)] += len(span["text"])
    return counts


def rank_heading_sizes(chars_by_size: Mapping[float, int], min_frequency: float, max_levels: int) -> dict[float, str]:
    """Map every font size above the dominant one to a heading level, largest first."""
    if not chars_by_size:
        return {}
    body_size = max(chars_by_size, key=chars_by_size.__getitem__)
    min_chars = sum(chars_by_size.values()) * min_frequency
    sizes = sorted((size for size, chars in chars_by_size.items() if size > body_size and chars > min_chars), reverse=True)
    return {size: f"H{min(rank, max_levels)}" for rank, size in enumerate(sizes, start=1)}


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
