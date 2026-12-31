"""
pdf_2_json_extractor - A high-performance PDF to JSON extraction library.

This library extracts structured content from PDF documents while preserving
document layout semantics such as headings (H1-H6) and body text, outputting
the extracted content as JSON.

Features:
- Layout-aware extraction with heading detection
- Multilingual support for various scripts
- High performance CPU-only processing
- Small footprint with minimal dependencies
- Offline operation with no internet required
"""

__version__ = "1.5.0"
__author__ = "Rushi Balapure"
__email__ = "rishibalapure12@gmail.com"

import os
from typing import Any

from .config import Config
from .exceptions import ConfigError, InvalidPDFError, PDFFileNotFoundError, PDFProcessingError, PdfToJsonError
from .extractor import PDFStructureExtractor
from .output import to_json, write_text_atomically

__all__ = [
    "PDFStructureExtractor",
    "Config",
    "PdfToJsonError",
    "PDFProcessingError",
    "PDFFileNotFoundError",
    "InvalidPDFError",
    "ConfigError",
    "extract_pdf_to_json",
    "extract_pdf_to_dict",
]


def extract_pdf_to_dict(pdf_path: str | os.PathLike[str]) -> dict[str, Any]:
    """
    Extract PDF content to a Python dictionary.

    Args:
        pdf_path: Path to the PDF file

    Returns:
        Dictionary containing the extracted PDF structure

    Raises:
        PdfToJsonError: If PDF processing fails
    """
    return PDFStructureExtractor().extract_text_with_structure(pdf_path)


def extract_pdf_to_json(pdf_path: str | os.PathLike[str], output_path: str | None = None) -> str:
    """
    Extract PDF content to a JSON string or file.

    Args:
        pdf_path: Path to the PDF file
        output_path: File to write. If omitted, the JSON itself is returned.

    Returns:
        The JSON string, or output_path when the JSON was written to a file

    Raises:
        PdfToJsonError: If PDF processing fails
    """
    json_str = to_json(extract_pdf_to_dict(pdf_path))
    if output_path:
        write_text_atomically(output_path, json_str)
        return output_path
    return json_str
