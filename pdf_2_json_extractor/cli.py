"""
Command-line interface for pdf_2_json_extractor library.
"""

import argparse
import os
import sys
from pathlib import Path

from . import __version__, extract_pdf_to_dict
from .exceptions import PdfToJsonError
from .output import to_json, write_new_text, write_text_atomically

EXAMPLES = """
Examples:
  pdf_2_json_extractor document.pdf                    # Extract to stdout (pretty)
  pdf_2_json_extractor document.pdf -o output.json    # Save to file
  pdf_2_json_extractor document.pdf --compact         # Compact JSON output
  pdf_2_json_extractor pdfs/ -o output/               # Process a directory
  pdf_2_json_extractor one.pdf two.pdf -o output/     # Process multiple PDFs
"""

STDOUT_PATH = "/dev/stdout"

Failure = tuple[Path, str]


def _scan_directory(directory: Path) -> tuple[list[Path], str | None]:
    """List the PDFs directly inside a directory, or explain why there are none."""
    if directory.is_symlink():
        return [], "directory symlinks are not supported"
    try:
        matches = [child for child in directory.iterdir() if child.is_file() and child.suffix.lower() == ".pdf"]
    except OSError as exc:
        return [], f"cannot scan directory: {exc}"
    return matches, None if matches else "no PDF files found in directory"


def _resolve_pdf_paths(raw_paths: list[str]) -> tuple[list[Path], list[Failure]]:
    """Resolve files and non-recursive directory contents deterministically."""
    found: list[Path] = []
    failures: list[Failure] = []
    for path in map(Path, raw_paths):
        if not path.exists():
            failures.append((path, "path not found"))
        elif path.is_dir():
            matches, problem = _scan_directory(path)
            found.extend(matches)
            if problem:
                failures.append((path, problem))
        else:
            found.append(path)
    unique = {os.path.abspath(path): path for path in found}
    return sorted(unique.values(), key=lambda path: str(path).casefold()), failures


def _run_single(pdf_path: Path, output: str | None, compact: bool) -> None:
    """Write one result to stdout or to a file, replacing an existing file."""
    json_str = to_json(extract_pdf_to_dict(pdf_path), compact=compact)
    if output and output != STDOUT_PATH:
        write_text_atomically(output, json_str)
        print(f"Successfully extracted PDF content to '{output}'")
        return
    sys.stdout.buffer.write(json_str.encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def _run_batch(pdf_paths: list[Path], output: str | None, compact: bool, failures: list[Failure]) -> int:
    """Write one file per PDF, continuing after per-file failures."""
    if output is None:
        raise ValueError("An output directory is required for multiple PDFs")
    if len({path.stem.casefold() for path in pdf_paths}) != len(pdf_paths):
        raise ValueError("Duplicate output stems would overwrite the same JSON file")
    output_dir = Path(output)
    output_dir.mkdir(parents=True, exist_ok=True)

    for path, message in failures:
        print(f"FAILED {path}: {message}", file=sys.stderr)
    failed = bool(failures)
    for pdf_path in pdf_paths:
        destination = output_dir / f"{pdf_path.stem}.json"
        try:
            write_new_text(destination, to_json(extract_pdf_to_dict(pdf_path), compact=compact))
        except (PdfToJsonError, OSError, ValueError) as exc:
            failed = True
            print(f"FAILED {pdf_path}: {exc}", file=sys.stderr)
        else:
            print(f"OK {pdf_path} -> {destination}", file=sys.stderr)
    return 1 if failed else 0


def _build_parser() -> argparse.ArgumentParser:
    """Define the command-line options."""
    parser = argparse.ArgumentParser(
        description="Extract structured content from PDF files and output as JSON",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=EXAMPLES,
    )
    parser.add_argument("pdf_paths", nargs="+", help="PDF file or directory paths to process")
    parser.add_argument("-o", "--output", help="Output file, or output directory for directories and multiple PDFs")
    parser.add_argument("--compact", action="store_true", help="Compact JSON output (no indentation)")
    parser.add_argument("--version", action="version", version=f"pdf_2_json_extractor {__version__}")
    return parser


def _wants_output_directory(output: str | None, raw_paths: list[str]) -> bool:
    """Return whether the output names a directory, however many PDFs were found."""
    if output is None:
        return False
    return output.endswith(("/", os.sep)) or any(Path(path).is_dir() for path in [output, *raw_paths])


def _run(args: argparse.Namespace) -> int:
    """Choose between single-file and batch processing and return the exit code."""
    pdf_paths, failures = _resolve_pdf_paths(args.pdf_paths)
    if not pdf_paths:
        for path, message in failures:
            print(f"Error: {path}: {message}", file=sys.stderr)
        return 1
    if len(pdf_paths) > 1 or failures or _wants_output_directory(args.output, args.pdf_paths):
        return _run_batch(pdf_paths, args.output, args.compact, failures)
    _run_single(pdf_paths[0], args.output, args.compact)
    return 0


def main() -> None:
    """Main CLI entry point."""
    args = _build_parser().parse_args()
    try:
        exit_code = _run(args)
    except (PdfToJsonError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    if exit_code:
        raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
