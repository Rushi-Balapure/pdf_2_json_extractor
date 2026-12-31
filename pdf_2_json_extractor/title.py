"""
Document title detection.
"""

from collections.abc import Iterable, Mapping

from .headings import continues_heading
from .lines import TextLine, join_lines

UNTITLED = "Untitled Document"
MAX_TITLE_LINES = 4  # longer runs of equally large lines are running text
PLACEHOLDER_TITLES = frozenset({"untitled", "untitled document", "document", "microsoft word"})


def metadata_title(metadata: Mapping[str, str] | None) -> str | None:
    """Return the title from the PDF metadata unless it is a placeholder."""
    title = " ".join(((metadata or {}).get("title") or "").split())
    normalized = title.casefold()
    if not title or normalized in PLACEHOLDER_TITLES or normalized.startswith("microsoft word -"):
        return None
    return title


def visual_title(lines: Iterable[TextLine], page_width: float, page_height: float) -> str:
    """Return the most prominent text of the first page, including wrapped lines."""
    candidates = [line for line in lines if not _is_page_number(line)]
    if not candidates:
        return UNTITLED
    best = max(candidates, key=lambda line: (line.font_size, _tie_break(line, page_width, page_height)))
    title_lines = _surrounding_lines(best, [line for line in candidates if line.font_size == best.font_size])
    stands_out = any(line.font_size < best.font_size for line in candidates)
    is_title = stands_out and len(title_lines) <= MAX_TITLE_LINES
    return " ".join(join_lines(title_lines if is_title else [best]).split())


def _surrounding_lines(line: TextLine, lines: list[TextLine]) -> list[TextLine]:
    """Return the run of closely spaced lines that contains the given one."""
    ordered = sorted(lines, key=lambda other: (other.top, other.left))
    start = end = ordered.index(line)
    while start > 0 and continues_heading(ordered[start - 1], ordered[start]):
        start -= 1
    while end + 1 < len(ordered) and continues_heading(ordered[end], ordered[end + 1]):
        end += 1
    return ordered[start : end + 1]


def _is_page_number(line: TextLine) -> bool:
    return line.text.isdigit() and len(line.text) <= 4


def _tie_break(line: TextLine, page_width: float, page_height: float) -> float:
    """Prefer wide, long lines in the upper half among equally large ones."""
    width_ratio = min(max((line.right - line.left) / max(page_width, 1.0), 0.0), 1.0)
    upper_half_bonus = 3.0 if line.top <= page_height * 0.5 else 0.0
    return width_ratio * 8.0 + min(len(line.text) / 40.0, 1.0) * 4.0 + upper_half_bonus
