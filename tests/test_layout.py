"""Tests for the visual reading order of lines on a page."""

import random
from pathlib import Path

import pytest

from pdf_2_json_extractor import Config, PDFStructureExtractor
from pdf_2_json_extractor.layout import order_lines
from pdf_2_json_extractor.lines import TextLine


class TestMultiColumnOrdering:
    """Test visual reading order for multi-column documents."""

    def test_left_column_precedes_right_column(self, two_column_pdf_path: Path):
        """Columns should be read left-to-right regardless of PDF block order."""
        result = PDFStructureExtractor().extract_text_with_structure(str(two_column_pdf_path))
        paragraphs = [paragraph for section in result["sections"] for paragraph in section["paragraphs"]]
        text = " ".join(paragraphs)

        assert text.index("LEFT-1") < text.index("LEFT-3") < text.index("RIGHT-1")

    def test_columns_are_separate_paragraphs(self, two_column_pdf_path: Path):
        """A transition between columns should force a paragraph boundary."""
        result = PDFStructureExtractor().extract_text_with_structure(str(two_column_pdf_path))
        paragraphs = [paragraph for section in result["sections"] for paragraph in section["paragraphs"]]

        assert any("LEFT-1" in paragraph and "LEFT-3" in paragraph for paragraph in paragraphs)
        assert any("RIGHT-1" in paragraph and "RIGHT-3" in paragraph for paragraph in paragraphs)
        assert not any("LEFT-1" in paragraph and "RIGHT-1" in paragraph for paragraph in paragraphs)

    @staticmethod
    def _line(text: str, left: float, top: float, right: float | None = None) -> TextLine:
        return TextLine(0, text, 11.0, left, top, right if right is not None else left + 100, top + 12)

    def test_single_column_is_sorted_top_to_bottom(self):
        """Source order should not override vertical order on one-column pages."""
        lines = [self._line("second", 50, 120), self._line("first", 50, 100)]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == ["first", "second"]

    def test_indentation_does_not_create_columns(self):
        """Overlapping indented text should remain one top-to-bottom flow."""
        lines = [
            self._line("base-1", 50, 100, 300),
            self._line("indent-1", 130, 120, 300),
            self._line("base-2", 50, 140, 300),
            self._line("indent-2", 130, 160, 300),
        ]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == ["base-1", "indent-1", "base-2", "indent-2"]

    def test_orders_three_columns_left_to_right(self):
        """Three detected columns should each retain top-to-bottom order."""
        lines = [
            self._line("right-1", 410, 100, 520),
            self._line("middle-2", 230, 120, 340),
            self._line("left-2", 50, 120, 160),
            self._line("right-2", 410, 120, 520),
            self._line("left-1", 50, 100, 160),
            self._line("middle-1", 230, 100, 340),
        ]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == [
            "left-1",
            "left-2",
            "middle-1",
            "middle-2",
            "right-1",
            "right-2",
        ]

    def test_full_width_line_separates_column_bands(self):
        """A gutter-crossing line should retain its vertical position."""
        lines = [
            self._line("right-above", 330, 100, 500),
            self._line("left-below", 50, 220, 180),
            self._line("separator", 50, 180, 500),
            self._line("right-below", 330, 220, 500),
            self._line("left-above", 50, 100, 180),
            self._line("right-above-2", 330, 120, 500),
            self._line("left-above-2", 50, 120, 180),
        ]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == [
            "left-above",
            "left-above-2",
            "right-above",
            "right-above-2",
            "separator",
            "left-below",
            "right-below",
        ]

    def test_hanging_indent_does_not_create_columns(self):
        """Short list labels and wrapped text should remain in row order."""
        lines = [
            self._line("label-1", 50, 100, 95),
            self._line("continuation-1", 130, 100, 300),
            self._line("label-2", 50, 140, 95),
            self._line("continuation-2", 130, 140, 300),
        ]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == [
            "label-1",
            "continuation-1",
            "label-2",
            "continuation-2",
        ]

    def test_margin_header_and_footer_do_not_create_a_column(self):
        """Centered running text should surround, not disrupt, body columns."""
        lines = [
            self._line("right-1", 330, 100, 500),
            self._line("footer", 180, 730, 420),
            self._line("left-2", 50, 120, 220),
            self._line("header", 180, 50, 420),
            self._line("right-2", 330, 120, 500),
            self._line("left-1", 50, 100, 220),
        ]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == [
            "header",
            "left-1",
            "left-2",
            "right-1",
            "right-2",
            "footer",
        ]

    def test_narrow_columns_still_use_column_order(self):
        """A wide gutter should distinguish narrow columns from indentation."""
        lines = [
            self._line("right-1", 330, 100, 370),
            self._line("left-2", 50, 120, 90),
            self._line("right-2", 330, 120, 370),
            self._line("left-1", 50, 100, 90),
        ]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == ["left-1", "left-2", "right-1", "right-2"]

    def test_staggered_columns_still_use_column_order(self):
        """Columns need not share matching line baselines."""
        lines = [
            self._line("right-1", 330, 130, 500),
            self._line("left-2", 50, 160, 220),
            self._line("right-2", 330, 190, 500),
            self._line("left-1", 50, 100, 220),
        ]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == ["left-1", "left-2", "right-1", "right-2"]

    def test_centered_multiline_separator_is_not_a_column(self):
        """A centered block between column bands should remain full-width."""
        lines = [
            self._line("right-above-1", 330, 100, 500),
            self._line("heading-2", 180, 200, 500),
            self._line("left-below-2", 50, 300, 220),
            self._line("right-below-1", 330, 280, 500),
            self._line("left-above-2", 50, 120, 220),
            self._line("heading-1", 180, 180, 500),
            self._line("right-above-2", 330, 120, 500),
            self._line("left-below-1", 50, 280, 220),
            self._line("right-below-2", 330, 300, 500),
            self._line("left-above-1", 50, 100, 220),
        ]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == [
            "left-above-1",
            "left-above-2",
            "right-above-1",
            "right-above-2",
            "heading-1",
            "heading-2",
            "left-below-1",
            "left-below-2",
            "right-below-1",
            "right-below-2",
        ]

    def test_adjacent_full_width_lines_share_a_flow(self):
        """A multi-line full-width block should remain one paragraph."""
        lines = [
            self._line("left-1", 50, 180, 220),
            self._line("full-2", 50, 120, 500),
            self._line("right-2", 330, 200, 500),
            self._line("full-1", 50, 100, 500),
            self._line("left-2", 50, 200, 220),
            self._line("right-1", 330, 180, 500),
        ]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered] == [
            "full-1",
            "full-2",
            "left-1",
            "left-2",
            "right-1",
            "right-2",
        ]
        assert ordered[0].flow == ordered[1].flow != ordered[2].flow

    def test_column_detection_can_be_disabled(self, two_column_pdf_path: Path):
        """Disabling detection should preserve the order stored in the PDF."""
        result = PDFStructureExtractor(Config(DETECT_COLUMNS=False)).extract_text_with_structure(two_column_pdf_path)
        text = " ".join(paragraph for section in result["sections"] for paragraph in section["paragraphs"])

        assert text.index("RIGHT-3") < text.index("LEFT-1")

    def test_stray_line_right_of_the_last_column_is_harmless(self):
        """A page number beside the header must not disable column detection."""
        lines = [self._line("page-number", 480, 40, 540)]
        for index in range(3):
            lines.append(self._line(f"right-{index}", 330, 100 + 20 * index, 540))
            lines.append(self._line(f"left-{index}", 50, 100 + 20 * index, 290))

        body = [line.text for line in order_lines(lines, 600) if line.text != "page-number"]

        assert body == ["left-0", "left-1", "left-2", "right-0", "right-1", "right-2"]

    def test_table_inside_a_column_does_not_bridge_the_gutter(self):
        """Table cells spread over one column must not chain it to the next."""
        lines = [self._line(f"right-{index}", 310, 100 + 14 * index, 550) for index in range(12)]
        lines += [self._line(f"left-{index}", 50, 100 + 14 * index, 290) for index in range(6)]
        for row in range(6):
            top = 190 + 14 * row
            lines += [self._line(f"cell-{row}-{col}", 60 + 55 * col, top, 85 + 55 * col) for col in range(5)]

        ordered = [line.text for line in order_lines(lines, 600)]

        assert ordered[:6] == [f"left-{index}" for index in range(6)]
        assert ordered[6:11] == [f"cell-0-{col}" for col in range(5)]
        assert ordered[-12:] == [f"right-{index}" for index in range(12)]

    def test_outdented_box_stays_in_its_column(self):
        """A box hanging slightly over the gutter is not full-width text."""
        lines = [self._line(f"left-{index}", 50, 100 + 20 * index, 290) for index in range(6)]
        lines += [self._line("box-0", 310, 140, 400), self._line("box-1", 310, 160, 400)]
        lines += [self._line(f"right-{index}", 322, 180 + 20 * index, 540) for index in range(3)]

        ordered = [line.text for line in order_lines(lines, 600)]

        assert ordered == [*(f"left-{index}" for index in range(6)), "box-0", "box-1", "right-0", "right-1", "right-2"]

    def test_list_labels_belong_to_the_column_they_introduce(self):
        """Hanging reference numbers start left of the text most lines align to."""
        lines = [self._line(f"left-{index}", 50, 100 + 20 * index, 290) for index in range(4)]
        for index in range(4):
            lines.append(self._line(f"text-{index}", 322, 100 + 20 * index, 540))
        lines += [self._line("1.", 306, 100, 312), self._line("2.", 306, 140, 312)]

        ordered = [line.text for line in order_lines(lines, 600)]

        assert ordered[:4] == ["left-0", "left-1", "left-2", "left-3"]
        assert ordered[4:] == ["1.", "text-0", "text-1", "2.", "text-2", "text-3"]

    def test_unaligned_line_next_to_a_column_is_not_a_footer(self):
        """Only text set apart from the columns is margin text."""
        lines = [self._line(f"left-{index}", 50, 100 + 14 * index, 290) for index in range(6)]
        lines += [self._line(f"right-{index}", 322, 100 + 14 * index, 540) for index in range(5)]
        lines += [self._line("left-end", 64, 184, 290), self._line("footer", 200, 260, 290)]

        ordered = [line.text for line in order_lines(lines, 600)]

        assert ordered == [
            *(f"left-{index}" for index in range(6)),
            "left-end",
            *(f"right-{index}" for index in range(5)),
            "footer",
        ]

    def test_short_last_line_stays_with_its_full_width_block(self):
        """The end of a wide paragraph may be too short to reach the gutter."""
        lines = [self._line("wide-1", 50, 200, 540), self._line("wide-2", 50, 214, 540), self._line("end.", 50, 228, 80)]
        for top in (100, 114, 260, 274):
            lines += [self._line(f"left-{top}", 50, top, 290), self._line(f"right-{top}", 310, top, 540)]

        ordered = order_lines(lines, 600)

        assert [line.text for line in ordered[4:7]] == ["wide-1", "wide-2", "end."]
        assert len({line.flow for line in ordered[4:7]}) == 1

    def test_column_directly_below_a_full_width_line_stays_a_column(self):
        """A line with a neighbor in the next column is not the end of a wide block."""
        lines = [self._line("wide", 50, 100, 540)]
        for top in (114, 128, 142):
            lines += [self._line(f"left-{top}", 50, top, 290), self._line(f"right-{top}", 310, top, 540)]

        ordered = [line.text for line in order_lines(lines, 600)]

        assert ordered == ["wide", "left-114", "left-128", "left-142", "right-114", "right-128", "right-142"]

    def test_short_centered_heading_separates_columns(self):
        """A heading centered over the gutter should split the columns around it."""
        lines = [self._line("Results", 295, 150, 345)]
        for top in (100, 120, 180, 200):
            lines += [self._line(f"right-{top}", 320, top, 540), self._line(f"left-{top}", 50, top, 300)]

        ordered = [line.text for line in order_lines(lines, 600)]

        assert ordered[4] == "Results"
        assert ordered[:4] == ["left-100", "left-120", "right-100", "right-120"]

    def test_gutter_never_moves_past_the_first_column(self):
        """Wide lines hanging left of a column must not leave the first one empty."""
        lines = [self._line("left-0", 50, 100, 280), self._line("left-1", 50, 115, 280)]
        lines += [self._line(f"right-{index}", 300, 100 + 15 * index, 500) for index in range(5)]
        lines += [self._line("wide-0", 270, 250, 520), self._line("wide-1", 270, 265, 520)]

        ordered = [line.text for line in order_lines(lines, 600)]

        assert ordered[:2] == ["left-0", "left-1"]
        assert ordered[2:7] == [f"right-{index}" for index in range(5)]

    def test_columns_of_short_words_are_columns(self):
        """Only numbers belong to the rows beside them; short terms are text."""
        lines = [self._line(f"left column text {index}", 50, 100 + 14 * index, 260) for index in range(6)]
        lines += [self._line(f"n{index}", 320, 100 + 14 * index, 332) for index in range(6)]

        ordered = [line.text for line in order_lines(lines, 600)]

        assert ordered[6:] == [f"n{index}" for index in range(6)]

    def test_lines_know_the_right_edge_of_their_column(self):
        """Wrapping can only be judged against the space a line had."""
        lines = [self._line("full width", 50, 60, 550)]
        for top in (100, 114, 128):
            lines += [self._line("left", 50, top, 290), self._line("right", 310, top, 540)]

        edges = {line.text: line.column_right for line in order_lines(lines, 600)}

        assert edges == {"full width": 550, "left": 290, "right": 540}

    def test_page_numbers_stay_with_their_contents_entries(self):
        """A column of numbers belongs to the rows it labels."""
        lines = []
        for index in range(5):
            lines += [self._line(str(index * 7), 500, 100 + 16 * index, 512)]
            lines += [self._line(f"Chapter {index}", 50, 100 + 16 * index, 110)]

        ordered = [line.text for line in order_lines(lines, 600)]

        assert ordered[:4] == ["Chapter 0", "0", "Chapter 1", "7"]

    def test_fragments_of_one_row_are_read_left_to_right(self):
        """Slightly different baselines on one row should not reorder it."""
        lines = [self._line("third", 330, 99.6), self._line("first", 50, 100.4), self._line("second", 190, 100.0)]

        assert [line.text for line in order_lines(lines, 600)] == ["first", "second", "third"]


def test_ordering_never_loses_or_repeats_lines():
    """Whatever the layout, the result must be a permutation of the input."""
    for seed in range(3000):
        lines = _random_page(random.Random(seed))

        ordered = order_lines(lines, 600)

        assert sorted(line.text for line in ordered) == sorted(line.text for line in lines), seed
        assert [line.flow for line in ordered] == sorted(line.flow for line in ordered), seed


def _random_page(rng: random.Random) -> list[TextLine]:
    """Place lines on a few shared left edges, as columns, tables and boxes do."""
    edges = [(rng.uniform(20, 500), rng.uniform(20, 300)) for _ in range(rng.randint(1, 5))]
    lines = []
    for number in range(rng.randint(0, 40)):
        (left, width), row = rng.choice(edges), rng.randint(0, 30)
        lines.append(TextLine(0, f"line {number}", 10.0, left, 50 + 15 * row, left + width, 62 + 15 * row))
    return lines


@pytest.mark.parametrize(
    ("page", "phrases"),
    [
        (
            1,
            [
                "Background and",
                "The field of Biomedical Natural Language Processing",
                "Gene-Disease-Phenotype",
                "relations [6]",
                "Given the ubiquity",
            ],
        ),
        (
            5,
            [
                "Precision, Recall and F1 scores are averaged across all",
                "able in many applications of BioNLP, especially those",
                "Per-section Precision",
                "Macro Average",
                "contributing to biocuration",
                "LA-PDFText is designed to be a baseline system",
            ],
        ),
        (
            8,
            [
                "are 0.532 and 0.632",
                "Since the introduction of Portable Document Format",
                "separates the segmentation and classification phases",
                "One recent effort aimed at recovering",
                "LA-PDFText is built using non-commercial",
            ],
        ),
    ],
)
def test_two_column_paper_is_read_column_by_column(real_pdf_path: Path, page: int, phrases: list[str]):
    """Real pages with headers, tables and mixed widths should read in print order."""
    result = PDFStructureExtractor(Config(INCLUDE_PAGE_NUMBERS=True)).extract_text_with_structure(real_pdf_path)
    parts: list[str] = []
    for section in result["sections"]:
        if section.get("page") == page:
            parts.append(section["title"])
        parts.extend(paragraph["text"] for paragraph in section["paragraphs"] if paragraph["page"] == page)
    text = " ".join(parts)

    positions = [text.find(phrase) for phrase in phrases]

    assert -1 not in positions
    assert positions == sorted(positions)
