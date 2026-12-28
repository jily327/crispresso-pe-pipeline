# JADE 1.3.0 · Local projects and analysis queues

This build keeps the 1.2.1 analysis engine, measurement definitions, final verification and default of two requested workers. The engine still chooses the effective worker count under CPU and memory constraints. Project features are optional.

## Install a separate version

Use Linux or WSL2, Python 3.12 with venv, Docker Desktop with WSL integration or Linux Docker, and the qualified local image listed in [the runtime guide](jade-1.2.md). Keep the earlier installation and its credential directory. Finish or recover work in the version that created it.

From a trusted extracted bundle, review the supplied checksums and run the following commands in the Linux filesystem.

```bash
bash install-release.sh --check
bash install-release.sh
"$HOME/jade-1.3.0/run-oneclick.sh"
```

The installer checks each component against SHA256SUMS, installs pinned dependencies from the configured package index, checks the wheel version, probes the Docker wrapper and refuses to overwrite an existing release. Checksums detect corruption. Authenticate the source of your bundle separately. No remote update runs during an analysis. To roll back, stop the server and use the prior version's launcher. Keep the new version to resume its own unfinished runs. For Windows use JADE.bat after installation in the default WSL distribution. A different port can be supplied with `--port 8876`. Keep the launch URL private.

To build from a source checkout use the locked Python requirements, `npm ci && npm run build` in frontend, then `python viewer_build.py` and `python -m build --no-isolation` at the repository root. Install the wheel into a new virtual environment and use desktop/install-runtime.sh as described in the runtime guide. The ZIP installer expects the bundled files in a flat directory.

## Set up one analysis or a batch

1. Open **New Analysis → Project setup**. Choose a local project. Use **Check system** to inspect the package version, WSL, Docker image availability, backend, CPU, memory, input accessibility, output space and locks. Checks are advisory. A local image listing cannot attest to the image used by an earlier analysis. Verify cloud-only files are downloaded before upload.
2. Pick a mode and enter the target configuration, or explicitly choose a version from the reference library. A saved template includes settings, targets and sample metadata. It clears file capabilities and output names. Loading settings keeps the current samples. Duplicating also restores the saved samples. Inspect the displayed differences. The optional reference source is hashed in the browser, up to 16 MiB. Reselect it to compare it with its saved checksum. In browsers with the File System Access API, **Watch a reference file** reopens the selected file on focus and every 30 seconds while Setup is mounted. A mismatch or read failure blocks setup submission until addressed. Monitoring ends on leaving Setup. Queued jobs use the reviewed target snapshot. The target snapshot and source file have distinct digests. A source file is metadata and is never parsed as a target automatically. Every version still requires validation.
3. For one analysis use the existing inputs and Review. **Queue reviewed analysis** is available inside Project setup after a successful Review. **Run Analysis** still requests immediate execution through the original supervisor.
4. For a batch, set analysis name, output parent, a new workspace prefix and the configuration shared by the pools. Open **Match an Excel worksheet to FASTQ pools**. Select a plain XLSX and map the text pool ID, barcode ID, sample name, editor, treatment, DPI and biological replicate. Custom libraries also need both barcode sequences. A worksheet and a pool may each contain multiple targets. Map the target column explicitly, then select one exact target per batch. Review all unmapped columns, excluded rows and the configured target alongside the worksheet name. Confirm that differing names mean the same target. With no target mapping, explicitly confirm that all rows belong to the configured target. With no sample role mapping, explicitly confirm experimental roles. Each pool is validated independently by the official sample importer. The original workbook remains unchanged.
5. Use visible, plain worksheets with unique headers in a row from 1 to 50. Enter the worksheet name manually if the active sheet has no usable header. This project adapter accepts up to ten sheets, 2 MiB compressed, 16 MiB expanded, 100 columns, 1,000 sample rows and 100 pools. No macros, external relationships, hidden cells, formulas in mapped cells or merged ranges. Use text for IDs. Export a plain copy of a more complex lab workbook.
6. Select a folder or launcher-registered files. A pool named `A_S1_L001` matches `A_S1_L001_R1_001.fastq.gz` and its R2 mate. Use exact prefixes including lane information. Files for pools containing only excluded rows are listed and ignored. Missing, unknown, duplicate or mismatched pairs block the batch. The same pool can be reused for another target. Output names include the target. No lane merging or approximate matching occurs. Browser files use ordinary durable uploads, which may consume additional storage. Validated launcher inputs avoid this copy.
7. Review all plans and warnings before **Queue all reviewed pools**. Each has an independent output name. Changing the target or confirmations invalidates the preview. When a barcode ID or sequence pair is shared across targets in one pool, check independently that the amplicons are dissimilar before proceeding. Row selection does not separate reads sharing a barcode. Similar amplicons may produce incorrect measurements even when QC passes. Acknowledgment cannot establish accuracy. Neither mapping nor queue insertion starts the engine.

## Running and recovering

Open **Projects & queue**. Jobs across projects run serially. Reorder waiting entries, remove pending entries or pause after the current job. Cancellation uses the existing Run status controls. An observed failure or partial backend failure stops subsequent dispatch by default. An elapsed time limit also stops dispatch by default. **Continue independent jobs** allows the next job after a timeout, failure or warning. Manual cancellation always pauses the queue. The queue displays the stop reason and remaining count when work is left. A rough workload estimate uses prior successful jobs. It can be inaccurate across different datasets. Notifications require browser permission with the project page open. A screen wake lock requires a visible, supported browser. Neither guarantees host uptime. Keep the local server running.

After a restart the queue is stopped. Re-register the same launcher inputs and output parents. Owned uploads are resolved only in the original private upload directory. The queue checks package version, reviewed identities, content and destination before dispatch. A job interrupted mid-run is moved to history on the next start and requires separate inspection. It is never automatically resubmitted. Use **Recover Analysis** with the original version and, if necessary, `--recover-workspace /absolute/path`. A rare external fastp stall remains possible. Inspect before cancelling a long run. An optional elapsed limit requests supervised cancellation, even if a legitimate job is progressing. Set JADE_JOB_LIMIT_MINUTES to an integer between 1 and 10080 before launching the server. The default 0 disables the limit. It applies per running GUI worker, including recovery, and excludes waiting in the queue and final viewer publication. Cleanup can take additional time. Inspect recovery before retrying.

For interrupted workspaces, choose individual metrics::sample::target entries or whole families in the recovery preview. Check affected stages, dependency closure and removal paths. Other unfinished work will also run. Back up first. Completed workspaces remain read-only in the recovery UI. Forced recovery can replace owned downstream outputs. To preserve the earlier result, select Copy to new analysis on a queue history entry. Select inputs and a fresh output, validate again and compare the completed runs. No automatic per-read or per-sample replacement takes place.

## History and exports

Completed queued jobs are indexed automatically. Link an earlier completed run using **Open Existing Analysis → Project history, performance & figures → Save to project**. Verify its experiment date. Use the same snapshot to update notes. The project index stores metadata and local notes. A project label never grants filesystem access. Register original folders in each session so JADE can reverify the source. Search uses stored metadata and can be stale. Project comparison, exports and opening results recheck the scientific snapshots. A report is a point-in-time copy. Download it again after changes.

- **Project Excel** writes a new workbook for the selected snapshots. It keeps separate QC, individual native references, routed diagnostics, failed executions, sample metadata, definitions and run history. The five observation sheets append Role and Biologically eligible. QC-only observations can still have a reportable measurement. Historical observations without recorded eligibility show Not recorded. Counts beyond Excel precision use text. An unavailable percentage stays blank. Percent values in All Results are on the 0–100 scale. No counts are pooled across runs. A reanalysis has its own snapshot.
- **Compare two** displays runtime and input identity separately from differences in stored observations. Check definitions, profiles, target identity and QC before interpretation. The comparison lists changes and cannot establish equivalence across different experimental designs.
- **Check storage** groups direct inputs and scientific workspace files by content digest. It omits external archive trees, presentation files and unrelated uploads. Hard links can affect apparent savings. Nothing is deleted. **Copy workspace ZIP** is capped at 128 MiB. Keep external inputs, original paths, credentials and workbooks separately. This is not a portable recovery bundle.
- **Figures** use one selected series, reportable and biologically eligible observations only. Each dot is an observation. Bars display unweighted means. Boxes are descriptive. Check group membership before publication. PNG, SVG, PDF and a tab-separated Prism/Excel table are available. No statistical test is added.
- Workbook integrity and scientific snapshot verification share a single periodic request. It waits for completion before the next request, normally 10 seconds in the foreground and 60 seconds when the browser tab is hidden. Focus and result tab changes prompt verification. Backends still rehash bytes. Diagnostic times may be absent for historical runs. Cumulative parallel times can overlap and cannot be summed as elapsed time.

## Storage and deployment limits

Project metadata and queued drafts are stored in projects-v1.sqlite3 under the private upload root (normally ~/.local/share/peanalyzer/uploads). The directory must be account-owned with mode 0700. It contains sensitive sample and target metadata, is shared by local sessions using that root and is outside scientific workspaces. Use distinct private roots for independent users. Protect the database, source files and backups. Never expose the loopback viewer to a network. Use a separate upload root for test sessions.

## Optional desktop tools

In Windows PowerShell, use the trusted extracted script to check specified files, the default WSL distribution, installed JADE command and Docker. Add -Launch to start the tray monitor and keep the console minimized. It displays generic job states. OS notification settings can suppress balloons. The file check reads Windows flags only. Providers may omit flags. Confirm downloads in Drive. No automatic hydration or cleanup is performed.

```powershell
.\JADE-Windows.ps1 -InputPath @("H:\example\input.xlsx") -Launch
```

From the installed Linux directory, run the following command to query the public GitHub releases API on demand.

```bash
./venv/bin/python jade_update.py
```

Use --install-sha256 with an independently authenticated ZIP checksum only after reviewing the new release and pausing queues. A release must be a stable numeric tag with a flat JADE-x.y.z.zip asset. Installation uses that trusted bundle's scripts, holds the GUI worker lease and leaves the current installation in place. Stop independent CLI analyses manually. No automatic switching or migration takes place. A branch or PR is insufficient for this updater.

## Reproduce the offline timing check

Use the source distribution with the two versions installed separately. Both Python environments need the locked developer and viewer dependencies. The comparison creates a unique directory and uses only repository fixtures. Keep the machine idle during timing.

```bash
python scripts/jade_project_benchmark.py "$HOME/jade-1.2.1/venv/bin/python" "$HOME/jade-1.3.0/venv/bin/python" "$HOME"
```

The test uses four samples and two references, each with 150 synthetic pairs per sample (1,200 pairs total). It alternates the releases for eight runs with one worker, checks input and read-level result identities, and flags a median slowdown above 10% both before and after completion and Excel generation. The new release also writes a project index entry. The test uses a backend double. Measure Docker and the intended workstation separately.
