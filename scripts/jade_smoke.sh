#!/usr/bin/env bash
# From the extracted source directory with the new virtual environment active.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
python -m pip check
jade --version
peanalyzer --version
python viewer_build.py
python -m pytest -q tests/test_jade.py tests/test_desktop_summary.py tests/test_r3_profile_workflow.py
if [[ "${1:-}" == --docker ]]; then
  peanalyzer-crispresso --version
  output=$(mktemp -d "$HOME/jade-smoke.XXXXXXXX")
  echo "Synthetic results: $output"
  python scripts/jade_benchmark.py "$output" --samples 4 --workers 2 --cache on --repeats 1
  jade export-excel --output "$output"/JADE-A-*/01-strict-w2-cache1/workflow
fi
