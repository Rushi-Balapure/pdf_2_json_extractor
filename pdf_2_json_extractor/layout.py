"""
Visual reading order for the text lines of one page.

Columns are found through their gutters: a position where many lines start and that
hardly any line crosses. Lines that do cross a gutter, such as titles and wide tables,
separate the columns above them from the columns below.
"""

from statistics import median
from typing import NamedTuple

from .lines import TextLine

MIN_COLUMN_PITCH_RATIO = 0.18  # of the page width; closer starts are indents or list labels
MIN_COLUMN_PITCH = 36.0
MIN_COLUMN_WIDTH_RATIO = 0.05  # of the page width; narrower text is a column of numbers in a table
MIN_COLUMN_LINES = 2
MIN_COLUMN_DENSITY = 0.15  # share of its height a column fills with text
MAX_CROSSING_RATIO = 0.5  # lines crossing a gutter, per line starting at it
MAX_OUTDENT = 36.0  # how far labels and boxes may start left of a column's main edge
MARGIN_GAP_RATIO = 2.0  # distance of headers and footers from the columns, in line heights
EDGE_TOLERANCE = 2.0
SEPARATOR_GAP_RATIO = 0.8
MIN_SEPARATOR_FONT_SIZE = 10.0

Flow = list[TextLine]


class _Edge(NamedTuple):
    """Lines that start at the same horizontal position."""

    start: float
    top: float
    bottom: float
    lines: Flow

    def is_text_column(self, min_width: float) -> bool:
        """Return whether the lines form a block of text rather than scattered remarks or numbers."""
        if len(self.lines) < MIN_COLUMN_LINES or median(line.right - line.left for line in self.lines) < min_width:
            return False
        filled = sum(line.bottom - line.top for line in self.lines)
        return filled >= MIN_COLUMN_DENSITY * (self.bottom - self.top)


def order_lines(lines: list[TextLine], page_width: float) -> list[TextLine]:
    """Return lines in reading order, numbering the flow each one belongs to."""
    gutters = _find_gutters(lines, page_width)
    flows = _split_at_gutters(lines, gutters) if gutters else [_sort_rows(lines)]
    return [line._replace(flow=number) for number, flow in enumerate(flows) for line in flow]


def _find_gutters(lines: list[TextLine], page_width: float) -> list[_Edge]:
    """Find where columns after the first one start, trying the most used edges first."""
    min_pitch = max(page_width * MIN_COLUMN_PITCH_RATIO, MIN_COLUMN_PITCH)
    gutters: list[_Edge] = []
    edges = _group_left_edges(lines)
    candidates = [edge for edge in edges if edge.is_text_column(page_width * MIN_COLUMN_WIDTH_RATIO)]
    for edge in sorted(candidates, key=lambda edge: len(edge.lines), reverse=True):
        if all(abs(edge.start - gutter.start) >= min_pitch for gutter in gutters) and _is_gutter(
            edge, lines, gutters, min_pitch
        ):
            gutters.append(_include_outdents(edge, edges, lines))
    return sorted(gutters)


def _group_left_edges(lines: list[TextLine]) -> list[_Edge]:
    """Group lines whose left edges coincide within the tolerance."""
    groups: list[Flow] = []
    for line in sorted(lines, key=lambda line: line.left):
        if groups and line.left - groups[-1][0].left <= EDGE_TOLERANCE:
            groups[-1].append(line)
        else:
            groups.append([line])
    return [
        _Edge(group[0].left, min(line.top for line in group), max(line.bottom for line in group), group)
        for group in groups
    ]


def _is_gutter(edge: _Edge, lines: list[TextLine], gutters: list[_Edge], min_pitch: float) -> bool:
    """Return whether an edge has text beside it on the left and is rarely crossed."""
    left_side = [
        line for line in lines if not _reaches_past(line, edge) and edge.start - line.left >= min_pitch
    ]
    if len(left_side) < MIN_COLUMN_LINES:
        return False
    if not any(line.top < edge.bottom and line.bottom > edge.top for line in left_side):
        return False
    # Judge every further gutter over the full height of the columns found so far. This
    # rejects the cells of a table that sits inside one of those columns.
    top = min(other.top for other in (edge, *gutters))
    bottom = max(other.bottom for other in (edge, *gutters))
    crossing = sum(_crosses(line, edge) and line.top < bottom and line.bottom > top for line in lines)
    return crossing <= MAX_CROSSING_RATIO * len(edge.lines)


def _include_outdents(gutter: _Edge, edges: list[_Edge], lines: list[TextLine]) -> _Edge:
    """Move a gutter left past list labels and boxes that start before the main text."""
    crossing = sum(_crosses(line, gutter) for line in lines)
    for edge in edges:
        is_near = gutter.start - MAX_OUTDENT <= edge.start < gutter.start
        if is_near and len(edge.lines) >= MIN_COLUMN_LINES and sum(_crosses(line, edge) for line in lines) <= crossing:
            return gutter._replace(start=edge.start)
    return gutter


def _crosses(line: TextLine, edge: _Edge) -> bool:
    return line.left < edge.start - EDGE_TOLERANCE and _reaches_past(line, edge)


def _reaches_past(line: TextLine, edge: _Edge) -> bool:
    return line.right > edge.start + EDGE_TOLERANCE


def _split_at_gutters(lines: list[TextLine], gutters: list[_Edge]) -> list[Flow]:
    """Assign lines to columns and order them around the full-width lines."""
    first_column = [line for line in lines if not _reaches_past(line, gutters[0])]
    edges = [max(_group_left_edges(first_column), key=lambda edge: len(edge.lines)), *gutters]
    aligned = {id(line) for edge in edges for line in edge.lines}
    top = min(edge.top for edge in edges)
    bottom = max(edge.bottom for edge in edges)

    full_width: Flow = []
    in_columns: list[tuple[int, TextLine]] = []
    above: TextLine | None = None  # the line crossing a gutter in the previous row
    for row in _group_rows(lines):
        crossing = [line for line in row if any(_crosses(line, gutter) for gutter in gutters)]
        for line in row:
            gap = max(top - line.bottom, line.top - bottom)
            is_margin_text = id(line) not in aligned and gap > MARGIN_GAP_RATIO * (line.bottom - line.top)
            is_block_end = above is not None and len(row) == 1 and _continues(above, line)
            if is_margin_text or is_block_end or line in crossing:
                full_width.append(line)
            else:
                in_columns.append((sum(_reaches_past(line, gutter) for gutter in gutters), line))
        above = crossing[-1] if crossing else None
    return _order_flows(in_columns, full_width)


def _continues(above: TextLine, line: TextLine) -> bool:
    """Return whether a line looks like the next line of the block above it."""
    is_same_style = line.font_size == above.font_size and abs(line.left - above.left) <= EDGE_TOLERANCE
    return is_same_style and line.top - above.bottom <= line.font_size * SEPARATOR_GAP_RATIO


def _order_flows(in_columns: list[tuple[int, TextLine]], full_width: Flow) -> list[Flow]:
    """Read the columns above each full-width block, the block, then what follows."""
    flows: list[Flow] = []
    remaining = in_columns
    for block in _group_full_width(full_width):
        block_top = min(line.top for line in block)
        flows.extend(_column_flows([item for item in remaining if item[1].top < block_top]))
        flows.append(block)
        remaining = [item for item in remaining if item[1].top >= block_top]
    return [*flows, *_column_flows(remaining)]


def _group_full_width(lines: Flow) -> list[Flow]:
    """Keep adjacent full-width lines together so they can form one paragraph."""
    blocks: list[Flow] = []
    for line in _sort_rows(lines):
        max_gap = max(line.font_size, MIN_SEPARATOR_FONT_SIZE) * SEPARATOR_GAP_RATIO
        if blocks and line.top - blocks[-1][-1].bottom <= max_gap:
            blocks[-1].append(line)
        else:
            blocks.append([line])
    return blocks


def _column_flows(in_columns: list[tuple[int, TextLine]]) -> list[Flow]:
    """Return the lines of each column, left column first."""
    return [
        _sort_rows([line for index, line in in_columns if index == column])
        for column in sorted({index for index, _ in in_columns})
    ]


def _sort_rows(lines: list[TextLine]) -> Flow:
    """Sort lines from top to bottom, and left to right where they share a row."""
    return [line for row in _group_rows(lines) for line in row]


def _group_rows(lines: list[TextLine]) -> list[Flow]:
    """Group lines that overlap vertically by at least half their height."""
    rows: list[Flow] = []
    for line in sorted(lines, key=lambda line: (line.top, line.left)):
        if rows and line.top < min(_middle(rows[-1][0]), _middle(rows[-1][-1])):
            rows[-1].append(line)
        else:
            rows.append([line])
    return [sorted(row, key=lambda line: line.left) for row in rows]


def _middle(line: TextLine) -> float:
    return (line.top + line.bottom) / 2
