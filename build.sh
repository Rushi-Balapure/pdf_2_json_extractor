#!/bin/bash
# Build the source distribution and wheel into dist/
set -euo pipefail
cd "$(dirname "$0")"

rm -rf build/ dist/ ./*.egg-info/
python3 -m build

echo
echo "Built packages:"
ls -l dist/
echo
echo "Install: pip install dist/pdf_2_json_extractor-*.whl"
echo "Publish: twine upload dist/*"
