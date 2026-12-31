"""In-process CLI tests for output routing and failure reporting."""

import json
import shutil
import sys
from pathlib import Path

import pytest

from pdf_2_json_extractor import cli


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch):
    """Return a callable that runs the CLI and gives back its exit code."""

    def _run(*args: object) -> int:
        monkeypatch.setattr(sys, "argv", ["pdf_2_json_extractor", *map(str, args)])
        try:
            cli.main()
        except SystemExit as exc:
            return int(exc.code or 0)
        return 0

    return _run


@pytest.fixture
def single_pdf_dir(real_pdf_path: Path, tmp_path: Path) -> Path:
    """Create a directory holding exactly one PDF."""
    directory = tmp_path / "pdfs"
    directory.mkdir()
    shutil.copyfile(real_pdf_path, directory / "only.pdf")
    return directory


@pytest.mark.parametrize("output_exists", [False, True])
def test_directory_with_one_pdf_writes_into_the_output_directory(
    run, single_pdf_dir: Path, tmp_path: Path, output_exists: bool
):
    """The number of PDFs in a directory must not change where output goes."""
    output = tmp_path / "out"
    if output_exists:
        output.mkdir()

    assert run(single_pdf_dir, "-o", f"{output}/") == 0

    assert [path.name for path in output.iterdir()] == ["only.json"]


def test_directory_with_one_pdf_prints_without_output(run, single_pdf_dir: Path, capfdbinary):
    """A single result should still be printable to stdout."""
    assert run(single_pdf_dir) == 0

    assert json.loads(capfdbinary.readouterr().out)["stats"]["page_count"] == 10


@pytest.mark.parametrize("suffix", ["", "/new/"])
def test_file_can_be_written_into_a_directory(run, real_pdf_path: Path, tmp_path: Path, suffix: str):
    """An existing directory, or a path ending in a slash, should receive <stem>.json."""
    assert run(real_pdf_path, "-o", f"{tmp_path}{suffix}") == 0

    assert (Path(f"{tmp_path}{suffix}") / f"{real_pdf_path.stem}.json").is_file()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need extra rights on Windows")
def test_differently_named_links_are_separate_inputs(run, single_pdf_dir: Path, tmp_path: Path):
    """Two names for one file should still give two results."""
    (single_pdf_dir / "alias.pdf").symlink_to(single_pdf_dir / "only.pdf")
    output = tmp_path / "out"

    assert run(single_pdf_dir, "-o", output) == 0

    assert sorted(path.name for path in output.iterdir()) == ["alias.json", "only.json"]


def test_same_file_given_twice_is_processed_once(run, single_pdf_dir: Path, tmp_path: Path, capsys):
    """A file listed next to its own directory is not a naming conflict."""
    output = tmp_path / "out"

    assert run(single_pdf_dir, single_pdf_dir / "only.pdf", "-o", output) == 0

    assert capsys.readouterr().err.count("OK ") == 1


def test_batch_continues_and_fails_when_one_input_is_bad(
    run, single_pdf_dir: Path, invalid_pdf_path: Path, tmp_path: Path, capsys
):
    """Good inputs should be written even when others cannot be."""
    output = tmp_path / "out"

    assert run(single_pdf_dir, invalid_pdf_path, tmp_path / "missing.pdf", "-o", output) == 1

    errors = capsys.readouterr().err
    assert (output / "only.json").exists()
    assert f"FAILED {invalid_pdf_path}" in errors
    assert f"FAILED {tmp_path / 'missing.pdf'}: path not found" in errors


def test_unusable_inputs_are_reported(run, tmp_path: Path, capsys):
    """With nothing to process the CLI should explain why."""
    assert run(tmp_path) == 1

    assert "no PDF files found" in capsys.readouterr().err


def test_batch_without_output_directory_is_rejected(run, real_pdf_path: Path, tmp_path: Path, capsys):
    """Several documents should never be mixed on stdout."""
    other = tmp_path / "other.pdf"
    shutil.copyfile(real_pdf_path, other)

    assert run(real_pdf_path, other) == 1

    assert "output directory" in capsys.readouterr().err


def test_conflicting_output_names_are_rejected(run, real_pdf_path: Path, tmp_path: Path, capsys):
    """Different files with one stem would overwrite each other."""
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        shutil.copyfile(real_pdf_path, tmp_path / name / "report.pdf")

    assert run(tmp_path / "a", tmp_path / "b", "-o", tmp_path / "out") == 1

    assert "Duplicate output stems" in capsys.readouterr().err


def test_compact_file_output(run, real_pdf_path: Path, tmp_path: Path):
    """--compact should apply to file output."""
    destination = tmp_path / "result.json"

    assert run(real_pdf_path, "-o", destination, "--compact") == 0

    assert "\n" not in destination.read_text(encoding="utf-8")
