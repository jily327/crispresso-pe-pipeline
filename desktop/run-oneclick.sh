#!/usr/bin/env bash
set -euo pipefail

# PEAnalyzer version-neutral WSL launcher with best-effort Windows browser opening.
release_dir=$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)
python_bin="$release_dir/venv/bin/python"
if [[ ! -x "$python_bin" ]]; then
  echo "Missing release virtual environment: $python_bin" >&2
  exit 1
fi
package_version=$("$python_bin" -c 'from importlib.metadata import version; print(version("crispresso-pe-pipeline"))')
if [[ ! "$package_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Unsupported installed release version: $package_version" >&2
  exit 1
fi
library_root=${PEANALYZER_LIBRARY_ROOT:-"$HOME/PEAnalyzer-analyses"}
output_root="$library_root/v$package_version"
mkdir -p -- "$output_root"
core_command=${PEANALYZER_CRISPRESSO:-"$release_dir/bin/CRISPResso"}
if [[ ! -x "$core_command" ]]; then
  echo "Set PEANALYZER_CRISPRESSO to your qualified CRISPResso 2.3.4 wrapper." >&2
  exit 1
fi
guarded_entry="$release_dir/venv/bin/peanalyzer-crispresso"
if [[ ! -x "$guarded_entry" || "$(readlink -f -- "$core_command")" != "$(readlink -f -- "$guarded_entry")" ]]; then
  echo 'This Docker desktop launcher requires the guarded runtime. Run desktop/install-runtime.sh for this new release and remove any legacy PEANALYZER_CRISPRESSO override.' >&2
  exit 1
fi
# Work from Linux home; avoid inheriting /mnt/c paths for the Docker wrapper.
cd "$HOME"
env -u DOCKER_HOST -u DOCKER_CONTEXT -u DOCKER_TLS -u DOCKER_TLS_VERIFY -u DOCKER_CERT_PATH docker --host=unix:///var/run/docker.sock info >/dev/null || {
  echo 'Start Docker Desktop from the Start menu (including per-user installations). Check WSL integration for this distribution and retry.' >&2
  exit 1
}
"$core_command" --version >/dev/null
printf 'Starting JADE %s\n' "$package_version"
printf 'Analysis library: %s\n' "$library_root"

# Keep the token-bearing URL in a private, unique log instead of using a static file.
launch_log=$(mktemp "${TMPDIR:-/tmp}/peanalyzer-launch.XXXXXXXX.log")
chmod 600 "$launch_log"

"$python_bin" -u -m peanalyzer.gui --workspace-library-root "$library_root" \
  --setup-output-root "$output_root" --run-crispresso "$core_command" "$@" \
  > "$launch_log" 2>&1 &
server_pid=$!
cleanup() {
  kill "$server_pid" 2>/dev/null || true
  wait "$server_pid" 2>/dev/null || true
  rm -f -- "$launch_log"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

url=""
for ((attempt=0; attempt<150; attempt++)); do
  url=$(grep -oEm1 'http://127\.0\.0\.1:[0-9]+/#[A-Za-z0-9_-]+' "$launch_log" || true)
  if [[ -n "$url" ]]; then
    break
  fi
  if ! kill -0 "$server_pid" 2>/dev/null; then
    echo 'ERROR: JADE exited before publishing its local URL. If the port is occupied, try --port 8876.' >&2
    wait "$server_pid"
    exit $?
  fi
  sleep 0.1
done

if [[ -n "$url" ]]; then
  if ! kill -0 "$server_pid" 2>/dev/null; then
    echo "JADE failed to start. If the port is occupied, try --port 8876." >&2
    exit 1
  fi
  show_private_url() {
    if [[ -t 1 ]]; then
      printf 'Private session URL (do not share): %s\n' "$url"
    else
      echo 'Open the launcher interactively to display the private link.' >&2
    fi
  }
  if command -v powershell.exe >/dev/null 2>&1; then
    # The URL is server-generated: localhost + port + URL-safe hash token only.
    # Start-Process uses the Windows default URL handler (no shell execution).
    if ! powershell.exe -NoProfile -NonInteractive -Command "Start-Process -FilePath '$url'" >/dev/null 2>&1; then
      show_private_url
      echo 'Browser auto-open failed; open the printed local URL manually.' >&2
    fi
  else
    show_private_url
    echo 'Windows PowerShell interop is unavailable; open the printed local URL manually.' >&2
  fi
else
  echo 'Browser auto-open skipped: no local URL appeared. Check the startup output.' >&2
fi

# Forward only fixed, non-sensitive job states to the optional tray monitor.
if [[ "${JADE_TRAY:-}" == 1 ]]; then
  tail --pid="$server_pid" -n +1 -f "$launch_log" | grep --line-buffered -Ex 'JADE_JOB (COMPLETED|FAILED|CANCELLED|WARNING)' &
fi

# Keep WSL running as long as the PEAnalyzer GUI server is running.
wait "$server_pid"
