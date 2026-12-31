#!/bin/bash
# Measure extraction time, excluding interpreter start-up.
# Usage: ./benchmark.sh [file.pdf ...]   (defaults to the PDFs in papers/)
set -euo pipefail

if [ $# -eq 0 ]; then
    set -- "$(dirname "$0")"/papers/*.pdf
fi

python3 - "$@" <<'PYTHON'
import statistics
import sys
import time

from pdf_2_json_extractor import __version__, extract_pdf_to_dict

ITERATIONS = 5

print(f"pdf_2_json_extractor {__version__}, median of {ITERATIONS} runs")
for path in sys.argv[1:]:
    timings = []
    for _ in range(ITERATIONS):
        start = time.perf_counter()
        result = extract_pdf_to_dict(path)
        timings.append(time.perf_counter() - start)
    seconds = statistics.median(timings)
    pages = result["stats"]["page_count"]
    print(f"{path}: {seconds:.3f}s for {pages} pages ({pages / seconds:.0f} pages/s)")
PYTHON
