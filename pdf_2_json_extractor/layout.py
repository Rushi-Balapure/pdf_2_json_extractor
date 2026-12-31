"""
Visual reading order for the text lines of one page.
"""

from .lines import TextLine

Flow = list[TextLine]


def order_lines(lines: list[TextLine], page_width: float) -> list[TextLine]:
    """Return lines in reading order, numbering the flow each one belongs to."""
    flows = _split_into_flows(lines, page_width)
    return [line._replace(flow=number) for number, flow in enumerate(flows) for line in flow]


def _split_into_flows(lines: list[TextLine], page_width: float) -> list[Flow]:
    clusters = _cluster_line_starts(lines, page_width)
    columns = _select_column_clusters(clusters)
    if len(columns) < 2:
        return [sorted(lines, key=_position)]

    centers = [sum(line.left for line in column) / len(column) for column in columns]
    boundaries = []
    for index in range(len(columns) - 1):
        next_left = min(line.left for line in columns[index + 1])
        rights = sorted(line.right for line in columns[index] if line.right < next_left)
        right_edge = rights[(len(rights) - 1) // 2] if rights else centers[index]
        boundaries.append((right_edge + next_left) / 2)
    column_ids = {id(line) for column in columns for line in column}
    selected = {id(column) for column in columns}
    rejected_ids = {
        id(line) for cluster in clusters if id(cluster) not in selected and len(cluster) >= 2 for line in cluster
    }
    column_top = min(line.top for column in columns for line in column)
    column_bottom = max(line.bottom for column in columns for line in column)
    full_width: list[TextLine] = []
    in_columns: list[tuple[int, TextLine]] = []
    for line in lines:
        outside = id(line) not in column_ids and (line.top < column_top or line.top > column_bottom)
        if id(line) in rejected_ids or outside or any(line.left < edge < line.right for edge in boundaries):
            full_width.append(line)
        else:
            column = min(range(len(centers)), key=lambda index: abs(line.left - centers[index]))
            in_columns.append((column, line))
    return _order_flows(in_columns, full_width)


def _select_column_clusters(clusters: list[Flow]) -> list[Flow]:
    candidates = [
        cluster
        for index, cluster in enumerate(clusters)
        if len(cluster) >= 2 and _density(cluster) >= 0.15 and not _spans_right(index, clusters)
    ]
    return [
        cluster
        for cluster in candidates
        if any(other is not cluster and _overlap(cluster, other) >= 10.0 for other in candidates)
    ]


def _spans_right(index: int, clusters: list[Flow]) -> bool:
    if index == 0 or index == len(clusters) - 1:
        return False
    rights = sorted(line.right for line in clusters[index])
    return rights[(len(rights) - 1) // 2] >= min(line.left for line in clusters[index + 1])


def _density(lines: Flow) -> float:
    top = min(line.top for line in lines)
    bottom = max(line.bottom for line in lines)
    return sum(line.bottom - line.top for line in lines) / (bottom - top) if bottom > top else 0.0


def _overlap(left: Flow, right: Flow) -> float:
    top = max(min(line.top for line in left), min(line.top for line in right))
    bottom = min(max(line.bottom for line in left), max(line.bottom for line in right))
    return max(bottom - top, 0.0)


def _cluster_line_starts(lines: list[TextLine], page_width: float) -> list[Flow]:
    clusters: list[Flow] = []
    threshold = max(page_width * 0.18, 36.0)
    for line in sorted(lines, key=lambda line: line.left):
        if clusters and line.left - clusters[-1][-1].left <= threshold:
            clusters[-1].append(line)
        else:
            clusters.append([line])
    return clusters


def _order_flows(in_columns: list[tuple[int, TextLine]], full_width: list[TextLine]) -> list[Flow]:
    flows: list[Flow] = []
    remaining = in_columns
    for group in _group_full_width(full_width):
        flows.extend(_column_flows([item for item in remaining if item[1].top < group[0].top]))
        flows.append(group)
        remaining = [item for item in remaining if item[1].top >= group[0].top]
    return [*flows, *_column_flows(remaining)]


def _group_full_width(lines: list[TextLine]) -> list[Flow]:
    groups: list[Flow] = []
    for line in sorted(lines, key=_position):
        if groups and line.top - groups[-1][-1].bottom <= max(line.font_size, 10.0) * 0.8:
            groups[-1].append(line)
        else:
            groups.append([line])
    return groups


def _column_flows(lines: list[tuple[int, TextLine]]) -> list[Flow]:
    return [
        sorted((line for index, line in lines if index == column), key=_position)
        for column in sorted({index for index, _ in lines})
    ]


def _position(line: TextLine) -> tuple[float, float]:
    return line.top, line.left
