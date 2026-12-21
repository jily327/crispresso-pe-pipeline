# JADE 1.2.0 · Jo's Analyzer for DNA Editing

## Windows and WSL installation

Use Linux or WSL2 with Python 3.12 and a working Docker engine. For Docker Desktop enable WSL integration in the intended distribution, then check `docker info`. Run in the Linux filesystem. Allow the Docker engine to bind mount the analysis and temporary directories. The managed backend uses the local Unix socket. No GPU is required.

Keep the v1.1.1 installation, old workspaces and any current symlink intact. Extract the delivery ZIP and run these commands from its root in WSL. The first line verifies the supplied package checksums. The installation refuses to replace an existing directory.

```bash
set -eu
sha256sum -c SHA256SUMS
new="$HOME/jade-1.2.0"
mkdir -m 700 "$new"
python3.12 -m venv "$new/venv"
source "$new/venv/bin/activate"
python -m pip install -r requirements-dev.lock -r requirements-gui.lock
python -m pip install --no-deps ./crispresso_pe_pipeline-1.2.0-py3-none-any.whl
python -m pip check
docker pull pinellolab/crispresso2@sha256:b7e7971a87769aa584d31d21e199a9abca5f641c4f889c2e807cb6324fc8ce0c
tar -xzf crispresso_pe_pipeline-1.2.0.tar.gz -C "$new"
cd "$new/crispresso_pe_pipeline-1.2.0"
bash desktop/install-runtime.sh "$new"
install -m 755 desktop/run-oneclick.sh "$new/run-oneclick.sh"
bash scripts/jade_smoke.sh --docker
"$new/run-oneclick.sh"
```

The JADE.bat launcher starts that separate installation through the default WSL distribution. Use the shell launcher inside the intended distribution if it is not the default. The local URL includes a private session token. Do not share it. For inspection without execution use `jade-viewer --view-only --workspace /absolute/path/to/completed`. Historical opening is read-only. To roll back, stop the new launcher, deactivate its virtual environment and open the original v1.1.1 launcher. Resume interrupted jobs with the original package, inputs and recovery credentials.

## Analysis settings

Use `jade run --help` for paired FASTQ and `jade analyze --help` for a verified archive. Both start a new workflow unless --resume is explicit. Existing input schemas and the single-target limit still apply. The GUI selects Standard on choosing PE or Indel. Workers can be 1, 2, 4 or 8. Two is the default in the new CLI and GUI. The lower-level Python API retains the serial default. The Linux CPU affinity, cgroup quota and memory estimate cap concurrency. The memory estimate reserves 512 MiB plus 2 GiB per job. These are scheduling assumptions, not guarantees for large libraries. The guarded Docker wrapper limits each container to one CPU. Use one worker for a low-resource machine.

|Policy|Default calculations|Interpretation|
|---|---|---|
|--qc-mode direct|Native anchors|Review each execution independently. Add --exact or --chromosome for supplementary processing. Multi-reference nuclease requires chromosome reconciliation.|
|--qc-mode standard|Native, routing and independent PE|Preserve independent observations when combined metrics are withheld. No rounding tolerance or averaging of anchors.|
|--qc-mode strict|Full legacy calculations|Keep the legacy gating and execution failure rules. The old release offered multiple scopes.|

Explicit --analysis-profile standard or advanced selects the historical calculation path. Omit the new QC options in that case. The legacy Standard profile did not run independent exact PE. The new calculation selection and reporting policy are recorded in workflow/plan.json. A resume with no new options reads the saved profile. Never reuse a previous output for a fresh run.

--no-auto-orientation rejects a required strand conversion. --no-depth-warning hides the Summary depth advisory while retaining the underlying QC. FASTQ validity, paired IDs, assignment integrity, reconciliation and valid coordinates remain mandatory. When --background-control is set, supply one biological negative control barcode from this analysis. A separate unbounded raw-minus-control fraction is descriptive only. Negative values remain negative. Experimental and control definitions must match. Check batch, window, biological design and control suitability before interpretation. No statistical testing or uncertainty adjustment is performed on differences.

## Reading results

The top-level JADE_Summary.xlsx starts with whole-target native results. Click the Excel download button after verification. The original HTML reports are downloads to keep active content outside the viewer. The overview shows assigned and aligned counts by run. Never sum or average overlapping reference populations. CRISPResso Prime-edited assignment / aligned reads includes reads with extra changes. Unmodified Prime-edited considers the effective window. Independent Exact PE uses exact PE / (exact WT + exact PE), a different eligible subset. A missing value is blank. Only a measured zero appears as zero. Indel is the union of insertion and deletion within the selected window. The insertion and deletion columns overlap. Substitution alone is excluded.

Reference variation compares full Prime-edited allele sequences against supplied intended references in backend orientation. It is a conservative concordance screen. It cannot attribute chromosome origin or biological causation, and partial alignments and mixed edits may be uninformative. Inspect alignment and allele evidence. No original counts are reclassified. Parameters retains zero-based positions and orientation evidence.

Each metrics cell preserves native_runs.json and measurements.json and the original files. The signed stage inventory binds their hashes. Runtime qualification, execution, recount and scientific eligibility have separate meanings. Missing, blocked or failed combined results are never filled from exact estimates. performance.json gives elapsed and cumulative seconds separately. Host CPU time and process high-water RSS describe the Python process only. Null means unknown, including container resource use where telemetry is unavailable. jade-reporting.json tracks workbook publication separately. Keep edited exports elsewhere. Use `jade export-excel --output PATH` to regenerate a missing workbook. It will not overwrite a pre-existing one.

## Repeatable local performance comparison

Run from the unpacked source. Use different empty destinations or a directory without existing benchmark names. Activate v1.1.1 and run the first command. Activate JADE and run the second. Both environments need the dev lock and their qualified backend wrapper. Run on an otherwise idle host. Record hardware and effective limits. A speedup is meaningful only on comparable workloads.

```bash
python scripts/jade_benchmark.py "$HOME/jade-benchmark" --workers 1 --cache off
python scripts/jade_benchmark.py "$HOME/jade-benchmark" --baseline "$HOME/jade-benchmark/1.1.1-w1-cache0/workflow"
```

Each run generates a synthetic four-sample two-copy fixture and compares scientific observations, counts, QC, statistics, routing and prepared reads, excluding presentation graphics and run-bound hashes. The harness stops on disagreements. For release testing run the complete regression suite using the installed wheel as in the repository CI.

### Reading the benchmark and progress display

The wall clock starts before input validation and the backend version check. For the installed Docker wrapper the version probe allows four minutes for container creation. Unmanaged probes retain the original one-minute timeout. The version requirement and image digest stay fixed. The setup time is part of the workflow total. Excel publication follows workflow verification and has its own time in jade-reporting.json. Add it only when comparing end-to-end exports. The sample-time estimate appears after at least three completed samples and thirty seconds of observed processing. Reused stages do not count as new work. Reporting and final verification are excluded.
