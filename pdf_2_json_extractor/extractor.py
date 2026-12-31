"""
PDF structure extractor with layout-aware text extraction.
"""

import logging
import os
import time
from collections.abc import Iterable, Iterator
from typing import Any

import pymupdf

from .config import Config
from .exceptions import InvalidPDFError, PDFFileNotFoundError, PDFProcessingError, PdfToJsonError
from .headings import continues_heading, is_bold_heading, next_heading_level, rank_heading_sizes
from .layout import order_lines
from .lines import TextLine, join_lines, starts_new_paragraph
from .pages import PageReader
from .title import metadata_title, visual_title

logger = logging.getLogger(__name__)


class PDFStructureExtractor:
    """
    Extracts headings and paragraphs from PDF files as JSON-ready dictionaries.

    font_size_histogram and heading_levels describe the last extracted document.
    """

    def __init__(self, config: Config | None = None):
        """
        Initialize the PDF structure extractor.

        Args:
            config (Config, optional): Configuration object. If None, uses default config.
        """
        self.config = config or Config()
        self.font_size_histogram: dict[float, int] = {}
        self.heading_levels: dict[float, str] = {}

    def extract_text_with_structure(self, pdf_path: str | os.PathLike[str]) -> dict[str, Any]:
        """
        Extract the title, sections and statistics of a PDF.

        Args:
            pdf_path: Path to the PDF file

        Returns:
            Dict[str, Any]: Dictionary containing extracted PDF structure

        Raises:
            PDFFileNotFoundError: If PDF file doesn't exist
            InvalidPDFError: If PDF file is corrupted
            PDFProcessingError: If processing fails
        """
        start_time = time.perf_counter()
        self.config.validate()
        if not os.path.exists(pdf_path):
            raise PDFFileNotFoundError(f"PDF file not found: {pdf_path}")

        try:
            with pymupdf.open(pdf_path) as doc:
                result = self._extract_document(doc)
        except pymupdf.FileDataError as e:
            raise InvalidPDFError(f"Invalid or corrupted PDF file: {e}") from e
        except PdfToJsonError:
            raise
        except Exception as e:
            raise PDFProcessingError(f"Failed to process PDF: {e}") from e

        processing_time = time.perf_counter() - start_time
        result["stats"]["processing_time"] = processing_time
        logger.info("Processing completed in %.2f seconds", processing_time)
        return result

    def analyze_font_sizes(self, doc: pymupdf.Document) -> tuple[dict[float, int], dict[float, str]]:
        """Return the characters per font size and the heading level of each larger size."""
        return self._analyze_fonts(PageReader(doc, self.config.OCR_LANGUAGE))

    def _extract_document(self, doc: pymupdf.Document) -> dict[str, Any]:
        """Extract one open document and return the public result dictionary."""
        if doc.needs_pass:
            raise PDFProcessingError("PDF is password-protected and cannot be extracted without a password")
        if len(doc) == 0:
            raise InvalidPDFError("PDF document is empty")
        reader = PageReader(doc, self.config.OCR_LANGUAGE)
        self.font_size_histogram, self.heading_levels = self._analyze_fonts(reader)
        title = metadata_title(doc.metadata) or self._first_page_title(reader)
        sections = self._build_sections(self._iter_lines(reader), self.heading_levels)
        return {
            "title": title,
            "sections": sections,
            "font_histogram": {str(size): count for size, count in sorted(self.font_size_histogram.items())},
            "heading_levels": {str(size): level for size, level in self.heading_levels.items()},
            "stats": {
                "page_count": len(doc),
                "processing_time": 0.0,
                "num_sections": len(sections),
                "num_headings": sum(section["level"].startswith("H") for section in sections),
                "num_paragraphs": sum(len(section["paragraphs"]) for section in sections),
            },
        }

    def _analyze_fonts(self, reader: PageReader) -> tuple[dict[float, int], dict[float, str]]:
        """Measure font sizes in the first pages and rank those used for headings."""
        usage = reader.measure_fonts(self.config.MAX_PAGES_FOR_FONT_ANALYSIS)
        heading_levels = rank_heading_sizes(usage, self.config.MIN_HEADING_FREQUENCY, self.config.MAX_HEADING_LEVELS)
        return dict(usage.chars), heading_levels

    def _iter_lines(self, reader: PageReader) -> Iterator[TextLine]:
        """Yield the lines of every page in reading order, one page at a time."""
        for page in reader.iter_pages():
            yield from order_lines(page.lines, page.width, self.config.DETECT_COLUMNS)

    def _first_page_title(self, reader: PageReader) -> str:
        """Return the title as it is printed on the first page."""
        page = reader.text_layer(0)
        return visual_title(order_lines(page.lines, page.width, self.config.DETECT_COLUMNS), page.width, page.height)

    def _classify_line(
        self, line: TextLine, heading_levels: dict[float, str], previous: TextLine | None = None
    ) -> str | None:
        """Return a heading level such as 'H1', or None for body text."""
        level = heading_levels.get(line.font_size)
        if level is None and self.config.USE_BOLD_AS_HEADING_SIGNAL and is_bold_heading(line, previous):
            return next_heading_level(heading_levels, self.config.MAX_HEADING_LEVELS)
        return level

    def _build_sections(self, lines: Iterable[TextLine], heading_levels: dict[float, str]) -> list[dict[str, Any]]:
        """Group lines into sections while buffering only the current heading or paragraph."""
        sections: list[dict[str, Any]] = []
        group: list[TextLine] = []
        group_level: str | None = None
        for line in lines:
            previous = group[-1] if group else None
            level = self._classify_line(line, heading_levels, previous)
            if previous:
                is_continued = continues_heading(previous, line) if level else not starts_new_paragraph(previous, line)
                if level != group_level or not is_continued:
                    self._append_group(sections, group_level, group)
                    group = []
            group.append(line)
            group_level = level
        if group:
            self._append_group(sections, group_level, group)
        return sections

    def _append_group(self, sections: list[dict[str, Any]], level: str | None, group: list[TextLine]) -> None:
        """Turn consecutive lines into a new section or into a paragraph of the last one."""
        if level is None:
            self._append_paragraph(sections, group)
            return
        section: dict[str, Any] = {"level": level, "title": join_lines(group), "paragraphs": []}
        if self.config.INCLUDE_PAGE_NUMBERS:
            section["page"] = group[0].page + 1
        sections.append(section)

    def _append_paragraph(self, sections: list[dict[str, Any]], paragraph: list[TextLine]) -> None:
        """Add a paragraph to the last section, opening one for text before any heading."""
        if not sections:
            sections.append({"level": "content", "title": None, "paragraphs": []})
        text = join_lines(paragraph)
        sections[-1]["paragraphs"].append(
            {"text": text, "page": paragraph[0].page + 1} if self.config.INCLUDE_PAGE_NUMBERS else text
        )
