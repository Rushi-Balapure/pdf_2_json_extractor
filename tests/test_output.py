"""Tests for JSON serialization and safe publication of output files."""

import os
import stat
import sys
from pathlib import Path

import pytest

from pdf_2_json_extractor import output
from pdf_2_json_extractor.output import to_json, write_new_text, write_text_atomically

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="POSIX file semantics")


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_to_json_is_pretty_by_default_and_compact_on_request():
    """Both serializers should keep Unicode readable."""
    data = {"title": "Été", "sections": []}

    assert to_json(data) == '{\n  "title": "Été",\n  "sections": []\n}'
    assert to_json(data, compact=True) == '{"title":"Été","sections":[]}'


@posix_only
@pytest.mark.parametrize("writer", [write_text_atomically, write_new_text])
def test_written_files_respect_the_umask(writer, tmp_path: Path):
    """Outputs should be as readable as any other file the user creates."""
    previous = os.umask(0o027)
    try:
        writer(tmp_path / "result.json", "{}")
    finally:
        os.umask(previous)

    assert _mode(tmp_path / "result.json") == 0o640


@pytest.mark.parametrize("writer", [write_text_atomically, write_new_text])
def test_failed_write_leaves_no_files(writer, tmp_path: Path):
    """Text that cannot be encoded should not leave a partial or temporary file."""
    with pytest.raises(UnicodeEncodeError):
        writer(tmp_path / "result.json", "\ud800")

    assert list(tmp_path.iterdir()) == []


@posix_only
def test_replacing_through_a_symlink_updates_its_target(tmp_path: Path):
    """A symlinked output path should stay a symlink."""
    target = tmp_path / "target.json"
    target.write_text("old", encoding="utf-8")
    link = tmp_path / "link.json"
    link.symlink_to(target)

    write_text_atomically(link, "new")

    assert link.is_symlink()
    assert target.read_text(encoding="utf-8") == "new"


@posix_only
def test_writes_directly_to_special_files():
    """Devices such as /dev/null cannot be replaced by a temporary file."""
    write_text_atomically("/dev/null", "discarded")

    assert not Path("/dev/null").is_file()


@posix_only
def test_stream_aliases_of_files_are_refused(tmp_path: Path):
    """Replacing the file behind /dev/fd/N would discard what the shell already wrote."""
    log = tmp_path / "log.txt"
    log.write_text("earlier line\n", encoding="utf-8")

    with log.open("a", encoding="utf-8") as stream, pytest.raises(OSError, match="open stream"):
        write_text_atomically(f"/dev/fd/{stream.fileno()}", "{}")

    assert log.read_text(encoding="utf-8") == "earlier line\n"


@posix_only
@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/dev/stdout", True),
        ("/dev/fd/3", True),
        ("/dev/../dev/fd/3", True),
        ("/proc/self/fd/1", True),
        ("/dev/shm/result.json", False),
        ("/home/user/dev/fd/3", False),
    ],
)
def test_stream_aliases_are_recognized_by_name(path: str, expected: bool):
    """The same paths must be recognized whether or not the system uses symlinks."""
    assert output._is_stream_alias(Path(path)) is expected


def test_new_file_is_never_overwritten(tmp_path: Path):
    """Exclusive creation should keep an earlier result."""
    destination = tmp_path / "result.json"
    destination.write_text("keep me", encoding="utf-8")

    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        write_new_text(destination, "new")

    assert destination.read_text(encoding="utf-8") == "keep me"
    assert list(tmp_path.iterdir()) == [destination]


def test_new_file_does_not_clobber_a_concurrent_writer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A destination created during publication should remain untouched."""
    destination = tmp_path / "result.json"

    def competing_link(source: Path, target: Path) -> None:
        destination.write_text("competitor", encoding="utf-8")
        raise FileExistsError

    monkeypatch.setattr(output.os, "link", competing_link)

    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        write_new_text(destination, "new")

    assert destination.read_text(encoding="utf-8") == "competitor"
    assert list(tmp_path.iterdir()) == [destination]


def test_new_file_works_without_hard_links(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """exFAT and many network or container mounts do not support hard links."""

    def unsupported_link(source: Path, target: Path) -> None:
        raise OSError("hard links are not supported")

    monkeypatch.setattr(output.os, "link", unsupported_link)
    destination = tmp_path / "result.json"

    write_new_text(destination, "new")

    assert destination.read_text(encoding="utf-8") == "new"
    assert list(tmp_path.iterdir()) == [destination]
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        write_new_text(destination, "newer")
