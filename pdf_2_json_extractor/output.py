"""
JSON serialization and safe publication of output files.
"""

import json
import os
import re
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

STREAM_ALIAS = re.compile(r"/dev/(stdin|stdout|stderr|fd/\d+)|/proc/.+/fd/\d+")


def to_json(result: dict[str, Any], *, compact: bool = False) -> str:
    """Serialize an extraction result, indented unless compact output is requested."""
    if compact:
        return json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    return json.dumps(result, ensure_ascii=False, indent=2)


def write_text_atomically(output_path: str | os.PathLike[str], content: str) -> None:
    """Write UTF-8 text, replacing the destination only once the content is complete."""
    destination = Path(output_path)
    if destination.exists() and not (destination.is_file() or destination.is_dir()):
        # Devices and pipes can be written to but not replaced.
        destination.write_text(content, encoding="utf-8")
        return
    if _is_stream_alias(destination):
        raise OSError(f"'{destination}' is an open stream, not a file that can be replaced")
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with _temporary_file(destination.parent, content) as temporary:
        os.replace(temporary, destination)


def _is_stream_alias(path: Path) -> bool:
    """Return whether a path such as /dev/fd/3 stands for a file a process has open."""
    # Judged by name: these paths are symlinks on Linux but not on macOS.
    return STREAM_ALIAS.fullmatch(os.path.abspath(path)) is not None


def write_new_text(destination: Path, content: str) -> None:
    """Write UTF-8 text to a new file, refusing to overwrite an existing one."""
    with _temporary_file(destination.parent, content) as temporary:
        try:
            _publish_new(temporary, destination)
        except FileExistsError as exc:
            raise FileExistsError(f"refusing to overwrite existing output '{destination}'") from exc


def _publish_new(temporary: Path, destination: Path) -> None:
    """Expose a finished file under its final name without replacing anything."""
    try:
        os.link(temporary, destination)
    except FileExistsError:
        raise
    except OSError:
        # The filesystem has no hard links: reserve the name exclusively, then replace it.
        destination.touch(exist_ok=False)
        os.replace(temporary, destination)


@contextmanager
def _temporary_file(directory: Path, content: str) -> Iterator[Path]:
    """Provide a finished sibling file, removed on exit unless it was moved away."""
    path = directory / f".pdf2json-{secrets.token_hex(8)}.tmp"
    try:
        # Exclusive open() rather than tempfile: the kernel then applies the caller's umask.
        with path.open("x", encoding="utf-8") as handle:
            handle.write(content)
        yield path
    finally:
        path.unlink(missing_ok=True)
