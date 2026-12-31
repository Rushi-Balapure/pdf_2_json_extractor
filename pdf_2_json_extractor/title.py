"""
Document title detection.
"""

from collections.abc import Iterable, Mapping

from .lines import TextLine

UNTITLED = "Untitled Document"
PLACEHOLDER_TITLES = frozenset({"untitled", "untitled document", "document", "microsoft word"})


def metadata_title(metadata: Mapping[str, str] | None) -> str | None:
    """Return the title from the PDF metadata unless it is a placeholder."""
    title = " ".join(((metadata or {}).get("title") or "").split())
    normalized = title.casefold()
    if not title or normalized in PLACEHOLDER_TITLES or normalized.startswith("microsoft word -"):
        return None
    return title


def visual_title(lines: Iterable[TextLine], page_width: float, page_height: float) -> str:
    """Return the most prominent line of the first page."""
    candidates = [line for line in lines if not _is_page_number(line)]
    if not candidates:
        return UNTITLED
    best = max(candidates, key=lambda line: (line.font_size, _tie_break(line, page_width, page_height)))
    return " ".join(best.text.split())


def _is_page_number(line: TextLine) -> bool:
    return line.text.isdigit() and len(line.text) <= 4


def _tie_break(line: TextLine, page_width: float, page_height: float) -> float:
    """Prefer wide, long lines in the upper half among equally large ones."""
    width_ratio = min(max((line.right - line.left) / max(page_width, 1.0), 0.0), 1.0)
    upper_half_bonus = 3.0 if line.top <= page_height * 0.5 else 0.0
    return width_ratio * 8.0 + min(len(line.text) / 40.0, 1.0) * 4.0 + upper_half_bonus
