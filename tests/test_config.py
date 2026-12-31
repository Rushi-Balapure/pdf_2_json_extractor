"""Tests for configuration defaults, environment variables and validation."""

from pathlib import Path

import pymupdf as fitz
import pytest

from pdf_2_json_extractor import Config, PDFStructureExtractor
from pdf_2_json_extractor.exceptions import ConfigError


class TestConfig:
    """Test Config class."""

    def test_config_defaults(self):
        """Default config values should be sensible."""
        config = Config()

        assert config.MAX_PAGES_FOR_FONT_ANALYSIS == 10
        assert config.MIN_HEADING_FREQUENCY == 0.001
        assert config.MAX_HEADING_LEVELS == 6
        assert config.DETECT_COLUMNS is True
        assert config.USE_BOLD_AS_HEADING_SIGNAL is False
        assert config.OCR_LANGUAGE == "eng"
        assert config.INCLUDE_PAGE_NUMBERS is False

    def test_ocr_language_reads_environment(self, monkeypatch: pytest.MonkeyPatch):
        """OCR language should be read when a Config instance is created."""
        monkeypatch.setenv("PDF_TO_JSON_OCR_LANGUAGE", "deu+eng")

        config = Config()

        assert config.OCR_LANGUAGE == "deu+eng"

    def test_page_numbers_read_environment(self, monkeypatch: pytest.MonkeyPatch):
        """Page traceability should be configurable when Config is created."""
        monkeypatch.setenv("PDF_TO_JSON_INCLUDE_PAGE_NUMBERS", "true")

        config = Config()

        assert config.INCLUDE_PAGE_NUMBERS is True

    def test_get_config_returns_dict(self):
        """get_config should return a dictionary representation."""
        config = Config()
        config_dict = config.get_config()

        assert isinstance(config_dict, dict)
        assert "max_pages_for_font_analysis" in config_dict
        assert config_dict["max_pages_for_font_analysis"] == 10

    def test_instances_are_independent(self):
        """Modifying one Config instance should not affect others."""
        config1 = Config()
        config2 = Config()

        # Modify config1
        config1.MAX_PAGES_FOR_FONT_ANALYSIS = 99

        # config2 should be unchanged
        assert config2.MAX_PAGES_FOR_FONT_ANALYSIS == 10
        assert config1.MAX_PAGES_FOR_FONT_ANALYSIS == 99

    def test_invalid_integer_env_names_the_variable(self, monkeypatch: pytest.MonkeyPatch):
        """Non-numeric integer settings should name the environment variable."""
        monkeypatch.setenv("PDF_TO_JSON_MAX_PAGES_FOR_FONT_ANALYSIS", "ten")

        with pytest.raises(ConfigError, match="PDF_TO_JSON_MAX_PAGES_FOR_FONT_ANALYSIS"):
            Config()

    def test_invalid_float_env_names_the_variable(self, monkeypatch: pytest.MonkeyPatch):
        """Non-numeric float settings should name the environment variable."""
        monkeypatch.setenv("PDF_TO_JSON_MIN_HEADING_FREQUENCY", "low")

        with pytest.raises(ConfigError, match="PDF_TO_JSON_MIN_HEADING_FREQUENCY"):
            Config()

    def test_rejects_out_of_range_numeric_settings(self, monkeypatch: pytest.MonkeyPatch):
        """Numeric configuration must stay inside the documented ranges."""
        monkeypatch.setenv("PDF_TO_JSON_MAX_PAGES_FOR_FONT_ANALYSIS", "0")
        with pytest.raises(ConfigError, match="MAX_PAGES_FOR_FONT_ANALYSIS"):
            Config()

        monkeypatch.delenv("PDF_TO_JSON_MAX_PAGES_FOR_FONT_ANALYSIS")
        monkeypatch.setenv("PDF_TO_JSON_MIN_HEADING_FREQUENCY", "1.5")
        with pytest.raises(ConfigError, match="MIN_HEADING_FREQUENCY"):
            Config()

        monkeypatch.delenv("PDF_TO_JSON_MIN_HEADING_FREQUENCY")
        monkeypatch.setenv("PDF_TO_JSON_MAX_HEADING_LEVELS", "7")
        with pytest.raises(ConfigError, match="MAX_HEADING_LEVELS"):
            Config()

    def test_extraction_rejects_mutated_out_of_range_config(self, tmp_path: Path):
        """Later assignment of invalid values should fail when extraction starts."""
        pdf_path = tmp_path / "config.pdf"
        doc = fitz.open()
        doc.new_page()
        doc.save(pdf_path)
        doc.close()

        config = Config()
        config.MAX_HEADING_LEVELS = 0
        extractor = PDFStructureExtractor(config)

        with pytest.raises(ConfigError, match="MAX_HEADING_LEVELS"):
            extractor.extract_text_with_structure(str(pdf_path))
