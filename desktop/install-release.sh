#!/usr/bin/env bash
# Run from the trusted, unpacked JADE bundle on Linux or WSL2.
set -euo pipefail
version=1.3.0
bundle=$(cd -- "$(dirname -- "$0")" && pwd -P)
cd "$bundle"
wheel="crispresso_pe_pipeline-$version-py3-none-any.whl"
dest="$HOME/jade-$version"
sha256sum --check --strict SHA256SUMS
for file in "$wheel" requirements-dev.lock requirements-gui.lock install-runtime.sh run-oneclick.sh JADE-Windows.ps1 jade_update.py; do
  grep -Fxq "$(sha256sum "$file")" SHA256SUMS || { echo "Unlisted component: $file" >&2; exit 1; }
done
if [[ "${1:-}" == --check ]]; then
  echo "JADE $version bundle verified."
  exit 0
fi
if [[ "$#" != 0 ]]; then echo 'Usage: bash install-release.sh [--check]' >&2; exit 2; fi
if [[ -e "$dest" || -L "$dest" ]]; then echo "Already installed or reserved: $dest" >&2; exit 1; fi
docker info >/dev/null
python3.12 -c 'import venv'
mkdir -m 700 -- "$dest"
python3.12 -m venv "$dest/venv"
python_bin="$dest/venv/bin/python"
"$python_bin" -m pip install -r requirements-dev.lock -r requirements-gui.lock
"$python_bin" -m pip install --no-deps "./$wheel"
"$python_bin" -m pip check
"$python_bin" -c 'import peanalyzer,sys; sys.exit(peanalyzer.__version__ != sys.argv[1])' "$version"
bash install-runtime.sh "$dest"
install -m 755 run-oneclick.sh "$dest/run-oneclick.sh"
install -m 644 jade_update.py JADE-Windows.ps1 "$dest/"
echo "Installed JADE $version. Existing installations remain available."
echo "Start with $dest/run-oneclick.sh"
