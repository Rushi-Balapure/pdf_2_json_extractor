"""
Visual reading order for the text lines of one page.

Columns are found through their gutters: a position where many lines start and that
hardly any line crosses. Lines that do cross a gutter, such as titles and wide tables,
separate the columns above them from the columns below.
"""

from typing import NamedTuple

from .lines import TextLine

MIN_COLUMN_PITCH_RATIO = 0.18  # of the page width; closer starts are indents or list labels
MIN_COLUMN_PITCH = 36.0
MIN_COLUMN_LINES = 2
MIN_COLUMN_DENSITY = 0.15  # share of its height a column fills with text
MAX_CROSSING_RATIO = 0.5  # lines crossing a gutter, per line starting at it
MAX_OUTDENT = 36.0  # how far labels and boxes may start left of a column's main edge
MARGIN_GAP_RATIO = 2.0  # distance of headers and footers from the columns, in line heights
EDGE_TOLERANCE = 2.0
SEPARATOR_GAP_RATIO = 0.8
MIN_SEPARATOR_FONT_SIZE = 10.0

Lines = list[TextLine]


class _Flow(NamedTuple):
    """Lines to be read one after another, and the right edge of the space they fill."""

    lines: Lines
    right: float


class _Edge(NamedTuple):
    """Lines that start at the same horizontal position."""

    start: float
    top: float
    bottom: float
    lines: Lines

    @property
    def is_text_column(self) -> bool:
        """Return whether the lines form a block of text rather than scattered remarks or numbers."""
        with_letters = sum(any(char.isalpha() for char in line.text) for line in self.lines)
        if len(self.lines) < MIN_COLUMN_LINES or with_letters * 2 < len(self.lines):
            return False
        filled = sum(line.bottom - line.top for line in self.lines)
        return filled >= MIN_COLUMN_DENSITY * (self.bottom - self.top)


def order_lines(lines: Lines, page_width: float, detect_columns: bool = True) -> Lines:
    """Return lines in reading order, each with its flow and the right edge of its column."""
    page_right = max((line.right for line in lines), default=0.0)
    if not detect_columns:
        flows = [_Flow(lines, page_right)]
    elif gutters := _find_gutters(lines, page_width):
        flows = _split_at_gutters(lines, gutters, page_right)
    else:
        flows = [_Flow(_sort_rows(lines), page_right)]
    return [
        line._replace(flow=number, column_right=flow.right) for number, flow in enumerate(flows) for line in flow.lines
    ]


def _find_gutters(lines: Lines, page_width: float) -> list[_Edge]:
    """Find where columns after the first one start, trying the most used edges first."""
    min_pitch = max(page_width * MIN_COLUMN_PITCH_RATIO, MIN_COLUMN_PITCH)
    gutters: list[_Edge] = []
    edges = _group_left_edges(lines)
    candidates = [edge for edge in edges if edge.is_text_column]
    for edge in sorted(candidates, key=lambda edge: len(edge.lines), reverse=True):
        if all(abs(edge.start - gutter.start) >= min_pitch for gutter in gutters) and _is_gutter(
            edge, lines, gutters, min_pitch
        ):
            gutters.append(_include_outdents(edge, edges, lines))
    return sorted(gutters)


def _group_left_edges(lines: Lines) -> list[_Edge]:
    """Group lines whose left edges coincide within the tolerance."""
    groups: list[Lines] = []
    for line in sorted(lines, key=lambda line: line.left):
        if groups and line.left - groups[-1][0].left <= EDGE_TOLERANCE:
            groups[-1].append(line)
        else:
            groups.append([line])
    return [
        _Edge(group[0].left, min(line.top for line in group), max(line.bottom for line in group), group)
        for group in groups
    ]


def _is_gutter(edge: _Edge, lines: Lines, gutters: list[_Edge], min_pitch: float) -> bool:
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


def _include_outdents(gutter: _Edge, edges: list[_Edge], lines: Lines) -> _Edge:
    """Move a gutter left past list labels and boxes that start before the main text."""
    crossing = sum(_crosses(line, gutter) for line in lines)
    for edge in edges:
        if len(edge.lines) < MIN_COLUMN_LINES or not gutter.start - MAX_OUTDENT <= edge.start < gutter.start:
            continue
        left_of_edge = sum(not _reaches_past(line, edge) for line in lines)
        if left_of_edge >= MIN_COLUMN_LINES and sum(_crosses(line, edge) for line in lines) <= crossing:
            return gutter._replace(start=edge.start)
    return gutter


def _crosses(line: TextLine, edge: _Edge) -> bool:
    return line.left < edge.start - EDGE_TOLERANCE and _reaches_past(line, edge)


def _reaches_past(line: TextLine, edge: _Edge) -> bool:
    return line.right > edge.start + EDGE_TOLERANCE


def _split_at_gutters(lines: Lines, gutters: list[_Edge], page_right: float) -> list[_Flow]:
    """Assign lines to columns and order them around the full-width lines."""
    first_column = [line for line in lines if not _reaches_past(line, gutters[0])]
    edges = [max(_group_left_edges(first_column), key=lambda edge: len(edge.lines)), *gutters]
    aligned = {id(line) for edge in edges for line in edge.lines}
    top = min(edge.top for edge in edges)
    bottom = max(edge.bottom for edge in edges)

    full_width: Lines = []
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
    return _order_flows(in_columns, full_width, page_right)


def _continues(above: TextLine, line: TextLine) -> bool:
    """Return whether a line looks like the next line of the block above it."""
    is_same_style = line.font_size == above.font_size and abs(line.left - above.left) <= EDGE_TOLERANCE
    return is_same_style and line.top - above.bottom <= line.font_size * SEPARATOR_GAP_RATIO


def _order_flows(in_columns: list[tuple[int, TextLine]], full_width: Lines, page_right: float) -> list[_Flow]:
    """Read the columns above each full-width block, the block, then what follows."""
    column_rights: dict[int, float] = {}
    for column, line in in_columns:
        column_rights[column] = max(line.right, column_rights.get(column, 0.0))
    flows: list[_Flow] = []
    remaining = in_columns
    for block in _group_full_width(full_width):
        block_top = min(line.top for line in block)
        flows.extend(_column_flows([item for item in remaining if item[1].top < block_top], column_rights))
        flows.append(_Flow(block, page_right))
        remaining = [item for item in remaining if item[1].top >= block_top]
    return [*flows, *_column_flows(remaining, column_rights)]


def _group_full_width(lines: Lines) -> list[Lines]:
    """Keep adjacent full-width lines together so they can form one paragraph."""
    blocks: list[Lines] = []
    for line in _sort_rows(lines):
        max_gap = max(line.font_size, MIN_SEPARATOR_FONT_SIZE) * SEPARATOR_GAP_RATIO
        if blocks and line.top - blocks[-1][-1].bottom <= max_gap:
            blocks[-1].append(line)
        else:
            blocks.append([line])
    return blocks


def _column_flows(in_columns: list[tuple[int, TextLine]], column_rights: dict[int, float]) -> list[_Flow]:
    """Return the lines of each column, left column first."""
    return [
        _Flow(_sort_rows([line for index, line in in_columns if index == column]), column_rights[column])
        for column in sorted({index for index, _ in in_columns})
    ]


def _sort_rows(lines: Lines) -> Lines:
    """Sort lines from top to bottom, and left to right where they share a row."""
    return [line for row in _group_rows(lines) for line in row]


def _group_rows(lines: Lines) -> list[Lines]:
    """Group lines that overlap vertically by at least half their height."""
    rows: list[Lines] = []
    for line in sorted(lines, key=lambda line: (line.top, line.left)):
        if rows and line.top < min(_middle(rows[-1][0]), _middle(rows[-1][-1])):
            rows[-1].append(line)
        else:
            rows.append([line])
    return [sorted(row, key=lambda line: line.left) for row in rows]


def _middle(line: TextLine) -> float:
    return (line.top + line.bottom) / 2
