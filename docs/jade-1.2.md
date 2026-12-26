# JADE 1.2.1 · Jo's Analyzer for DNA Editing

## Windows and WSL installation

Use Linux or WSL2 with Python 3.12 and a working Docker engine. For Docker Desktop enable WSL integration in the intended distribution, then check `docker info`. Run in the Linux filesystem. Allow the Docker engine to bind mount the analysis and temporary directories. The managed backend uses the local Unix socket. No GPU is required.

Keep the v1.2.0 installation, old workspaces and any current symlink intact. Extract the delivery ZIP and run these commands from its root in WSL. The first line verifies the supplied package checksums. The installation refuses to replace an existing directory.

```bash
set -eu
sha256sum -c SHA256SUMS
new="$HOME/jade-1.2.1"
mkdir -m 700 "$new"
python3.12 -m venv "$new/venv"
source "$new/venv/bin/activate"
python -m pip install -r requirements-dev.lock -r requirements-gui.lock
python -m pip install --no-deps ./crispresso_pe_pipeline-1.2.1-py3-none-any.whl
python -m pip check
docker image inspect pinellolab/crispresso2@sha256:b7e7971a87769aa584d31d21e199a9abca5f641c4f889c2e807cb6324fc8ce0c
tar -xzf crispresso_pe_pipeline-1.2.1.tar.gz -C "$new"
cd "$new/crispresso_pe_pipeline-1.2.1"
bash desktop/install-runtime.sh "$new"
install -m 755 desktop/run-oneclick.sh "$new/run-oneclick.sh"
bash scripts/jade_smoke.sh --docker
"$new/run-oneclick.sh"
```

Start Docker Desktop from the Windows Start menu. Per-user installs need no fixed Program Files path. Check the pinned image is present before installation. If absent, have the operator provision the exact digest separately. Use `"$new/run-oneclick.sh" --port 8876` if 8765 is occupied. Never send or record the private URL.

The JADE.bat launcher starts that separate installation through the default WSL distribution. Use the shell launcher inside the intended distribution if it is not the default. The local URL includes a private session token. Do not share it. For inspection without execution use `jade-viewer --view-only --workspace /absolute/path/to/completed`. Historical opening is read-only. To roll back, stop the new launcher, deactivate its virtual environment and open the original v1.2.0 launcher. Resume interrupted jobs with the original package, inputs and recovery credentials.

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

The top-level JADE_Summary.xlsx starts with whole-target native results. Click the Excel download button after verification. The original HTML reports are downloads to keep active content outside the viewer. Open Advanced settings to change individual policies or restore Standard with two workers. The CLI equivalents are `--extension-policy`, `--consistency-policy` and `--ambiguity-policy`, each accepting `preserve` or `strict`. Strict locks all three. Preserve shows compatible individual observations with warnings. Strict withholds affected individual percentages while retaining raw evidence. Neither policy certifies an incompatible aggregate. Disabled Exact PE is NOT_RUN (Not requested). Historical workspaces retain their saved calculation profile.

The overview shows reconciled integer numerators, denominators, native percentages, status and QC by whole-input reference. Chromosome results are computed on distinct routed populations. Never sum or average overlapping reference populations. CRISPResso Prime-edited assignment / aligned reads includes reads with extra changes. Unmodified Prime-edited considers the effective window. Independent Exact PE uses exact PE / (exact WT + exact PE), a different eligible subset. A missing value is blank. Only a measured zero appears as zero. Indel is the union of insertion and deletion within the selected window. The insertion and deletion columns overlap. Substitution alone is excluded.

Reference variation compares full Prime-edited allele sequences against supplied intended references in backend orientation. It reports full-length exact concordance, ambiguous agreement, not explained by supplied references or not assessable. A mismatch does not establish an editing byproduct. Partial and compound variation interpretation remains outside this screen. It cannot attribute chromosome origin or biological causation, and partial alignments and mixed edits may be uninformative. Inspect alignment and allele evidence. No original counts are reclassified. Parameters retains zero-based positions and orientation evidence.

Each metrics cell preserves native_runs.json and measurements.json and the original files. The signed stage inventory binds their hashes. Runtime qualification, execution, recount and scientific eligibility have separate meanings. Missing, blocked or failed combined results are never filled from exact estimates. performance.json gives elapsed and cumulative seconds separately. Host CPU time and process high-water RSS describe the Python process only. Null means unknown, including container resource use where telemetry is unavailable. jade-reporting.json tracks workbook publication separately. Keep edited exports elsewhere. Use `jade export-excel --output PATH` to regenerate a missing workbook. It will not overwrite a pre-existing one.

## Performance records and verification

Check the output directory containing `workflow_manifest.json`. The files are independent of the scientific completion record.

- `performance.json` describes the latest instrumented workflow session. It is written when a JADE policy is present in `workflow/plan.json` under `normalized_options.jade` and execution reached the scheduler. A failed session can replace an earlier timing record. Check its status and session ID.
- `jade-reporting.json` records the optional JADE workbook export attempt in the CLI or desktop app. Opening a historical result does not regenerate it. A standalone workflow API call does not perform this export.
- Older runs, legacy profiles, early exits or write failures can leave either file absent. Stage manifests in `workflow/stages` contain `started_at` and `ended_at`. Overlapping jobs and stages reused from another session make their sum unsuitable as a wall time estimate.

The `record_verification` object in new timing records reports calls to the prepared-input verifier and their cumulative seconds. This includes nested archive verification and may overlap across workers. The `demux_parsed` and `prepared_parsed` counters count sample recounts and comparisons attempted. The corresponding `_reused` counters count successful matches against earlier checks. These counts exclude unrelated parsing in other stages.

Every verification still hashes the files, checks the inventory and validates the metadata. Within one execution, successful record checks can be reused for identical compressed content, pair counts and applicable trim settings. The final audit starts with an empty cache. Each independent viewer open also starts fresh. Use `--no-cache` to disable record reuse, the geometry cache and the new routing cache during workflow execution.

### Routing and result display

The routing cache belongs to one sample and a fixed aligner. A lookup compares the complete reference string, oriented query string and equivalent alignment limit. A hit supplies the score, path count, ordered columns and span identity. The router still evaluates every read ID, Phred score, target projection, ambiguous placement, diagnostic and edit flank. It writes the usual ledger and independently verifies the routing partition. Controls use the uncached path.

At most 128 entries are retained. Each entry must fit a conservative bound of 2,048 columns across its paths. Oversized results use the streaming path. Exceeding the alignment limit still rejects that state. In `performance.json`, `routing_alignment_cache.hits` and `misses` count lookups during sample routing. The `bypasses` count is a subset of misses. A low hit rate is expected when the input contains many distinct sequences. The cache is in memory only.

The viewer rechecks the scientific snapshot after the optional Excel export, including failed attempts. Its polling and tab checks request an empty response after successful revalidation. They still hash the scientific files, external archives and inputs. A changed workspace invalidates the open view.

### Comparing builds

Use separate installations and new output directories for each build. Preserve the exact input files and options. Check effective concurrency, available memory, and backend identity before comparing wall times. Compare production outputs and audit trails in addition to timing counters. A shorter wall time alone cannot establish equivalence. No version change guarantees a particular speedup, especially with a slow storage driver or an external backend that dominates runtime.

## Completion, warnings and recovery

A completed Direct or Standard workflow can retain verified individual results when a different backend invocation failed. Check the completion warning and open QC. The CLI writes a warning to stderr and a `partial_backend_failures` object to JSON with distinct sample counts, identifiers, runs and reason codes. In Excel, check Summary, QC and CRISPResso before interpreting an affected sample. A failed execution is distinct from a skipped reference, a disabled measurement, low depth or a blocked aggregate.

After resolving a backend problem, use the original installation and repeat the original `jade run` or `jade analyze` command with the same inputs, options and output, adding `--resume --force metrics`. This recomputes the metrics stage and dependent outputs. A normal resume may reuse completed work, including a completed stage with partial failures. Keep older installations for their own workspaces. Use a separate empty destination when changing builds.

After a successful run or recovery, JADE verifies the summary against the completed workspace. It keeps matching exports and retains a superseded workbook, including edits, as `JADE_Summary.superseded-YYYYMMDDTHHMMSSZ.xlsx` with a numeric suffix on collision. Even a resume without new calculations can change the verified snapshot. You can move these archives elsewhere. Opening existing results does not refresh a workbook. If export fails, the workbook may be outdated or unavailable even when analysis succeeds. Close Excel, check permissions, move any old workbook to a safe location and run `jade export-excel --output PATH`. Do not rely on an unverified copy.

On GUI cancellation, allow up to 30 seconds for active worker cleanup and a separate five seconds for remaining descendants after worker exit. Wait for confirmed termination before using Inspect Recovery. Do not delete or steal a workspace lock.

## Repeatable local performance comparison

Run from the unpacked source in the activated JADE environment on an otherwise idle host. Keep the previous isolated installation with its own locks and guarded wrapper. Omit the legacy argument for candidate-only trials. Use a new directory for every study. Each invocation creates an exclusive directory and rotates the order across repeats.

```bash
python scripts/jade_benchmark.py "$HOME/jade-benchmark" --samples 16 --workers 1 2 4 8 --cache both --repeats 3 --legacy-python "$HOME/v111/venv/bin/python"
python scripts/jade_benchmark.py "$HOME/jade-benchmark" --category B --samples 16 --repeats 3 --legacy-python "$HOME/v111/venv/bin/python"
python scripts/jade_verify.py /absolute/path/to/wheel.whl --suite offline
```

A compares legacy Advanced with Strict on identical inputs, including full scientific outputs and allele content, excluding Excel and run-specific identifiers. B compares actual CLI and GUI profile defaults, plus alternative worker counts and analysis scopes, with applicable Excel export but no GUI startup. B requires the same native counts, not identical supplementary results. Repeat trials must match within each setting. Both suites derive expected integer counts from every synthetic sample. Use `--samples 4` for the original fixture. In the local verifier, `--suite docker` includes owned-container failure, cancellation and recovery plus a cache comparison. Close the GUI first. Use `--suite full --legacy-python PATH` for A and B. This can take hours.

The private container guard measures only its own backend with Linux getrusage, including reaped children. RSS peak is per process. The one-second aggregate of sampled main process RSS can miss short jobs and late peaks. Daemon overhead and page cache are excluded. Shared cgroup counters are never attributed to this analysis. Empty counters are unknown. Host child RSS is a process-lifetime high-water mark. Scheduling uses the measured quota and available memory with the existing conservative estimate. Cumulative measurements overlap across workers.

### Reading the benchmark and progress display

The wall clock starts before input validation and the backend version check. For the installed Docker wrapper the version probe allows four minutes for container creation. Unmanaged probes retain the original one-minute timeout. The version requirement and image digest stay fixed. The setup time is part of the workflow total. Excel publication follows workflow verification and has its own time in jade-reporting.json. Add it only when comparing end-to-end exports. The sample-time estimate appears after at least three completed samples and thirty seconds of observed processing. Reused stages do not count as new work. Reporting and final verification are excluded.
