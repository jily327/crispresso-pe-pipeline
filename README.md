# JADE 1.3.0 · Jo's Analyzer for DNA Editing

[Install, upgrade and roll back](docs/jade-1.3.md) · [Implementation matrix](docs/jade-matrix.md)

New CLI and desktop runs default to Standard with two requested sample workers. Open JADE_Summary.xlsx in the output directory for the native result, denominator, warnings and separate reference observations. The peanalyzer command and Python imports remain available.

## Changes in 1.3.0

[Project guide](docs/jade-1.3.md) · Map plain Excel sheets to paired FASTQ pools, save versioned reference settings, queue reviewed analyses and export verified project workbooks. The local dashboard supports comparison, QC navigation, storage inspection, performance details and figure downloads. Scientific execution retains the existing supervisor and integrity gates.

## Changes in 1.2.1

The router reuses alignment coordinates within each sample while evaluating every read's quality, identity and routing evidence independently. Repeated input verification still hashes every file. The final audit starts fresh. Result registration builds the viewer projection once and rechecks the scientific snapshot after workbook export.

See [performance counters and validation boundaries](docs/jade-1.2.md#performance-records-and-verification). Keep older installations for interrupted analyses. Use a new output directory for this build.

## Previous versions

The **1.1.1 candidate** prioritizes native results in both profiles and adds PE and nuclease Excel summaries. See the [reporting and workbook guide](docs/desktop-1.0.md#peanalyzer_summaryxlsx).

The **1.1.0 release candidate** adds strand-aware PE measurements, two-site haplotypes, multi-copy nuclease analysis and explicit empty negative controls. [Scientific definitions and migration](docs/v1.1-scientific-measurements.md) · [Qualification record](docs/validation/v110/README.md)

Version **1.0.1** addresses audit recovery, credentials, provenance and export findings; see [release notes](docs/release-notes-1.0.1.md) and [qualification](docs/validation/v1.0.1-audit-remediation/README.md).

Version **1.0.0** added Light/Dark themes, historical analysis discovery, a stable
Windows/WSL launcher, completed-folder reveal and a top-level PE summary workbook.
See [desktop use](docs/desktop-1.0.md). The previous release added browser FASTQ upload, official Excel sample-template
import, side-by-side primary PE metrics, and visible Run final verification.
See [input workflows, limits and metric definitions](docs/practical-ux-inputs.md).
Scientific calculations and M11C deletion-safety guarantees are preserved; the
v1.0.1 release notes describe recovery publication and credential changes.

Version 0.8.0 adds a separate CRISPResso-backed single-copy `indel_nuclease` mode
while preserving `precise_edit`. See [M8 nuclease contracts](docs/m8-nuclease.md)
for target schemas, TIGR–Tas windows, integer-count metrics and workflow limits.

**0.7.1 fixes terminal amplicon read-through in routing and exact-product assessment.**
Identity retains internal-error penalties and a separate conservative ambiguity veto;
exact WT/PE products require unique, state-symmetric whole-reference support.
See [D1/D2 qualification and limitations](docs/validation/readthrough/README.md).

**M7 (0.7.0) provides local end-to-end orchestration, validated resume and selective force.**
Use [`peanalyzer run` or `peanalyzer analyze`](docs/m7-workflow.md). Production
execution supports one biological target per workflow, including multiple copies;
multi-target planning is available, but execution fails closed pending a qualified
target-selection contract. Existing M2–M6.1 stages remain scientifically authoritative.
See [M7 qualification](docs/validation/m7/README.md).

**M6 (0.6.0) provides deterministic offline reporting from completed M5 results.**
Use [`peanalyzer report`](docs/m6-reporting.md) for sample-level SVG figures,
family-scoped contrast-effect figures, complete TSV tables and self-contained HTML.
The copied M5 JSON remains authoritative; reporting adds no statistical inference
or automated biological interpretation. M7 adds orchestration without changing that boundary.

**M5.1 (0.5.1) adds offline biological-sample aggregation and explicit exact
replicate-level contrasts with family-scoped BH correction.** Use
[`peanalyzer summarize` and `peanalyzer stats`](docs/m5-statistics.md). Reads are
not biological replicates. Target, copy and policy populations stay separate;
nonreportable measurements retain their status. Every participating sample must
have one result for every target represented in the run; partial coverage fails
closed. Metadata with no results remains unused. See
[M5.1 remediation](docs/validation/m51/README.md) and [M5 qualification](docs/validation/m5/README.md).

**M4 implements production PE measurements with explicit target and copy
populations, integer denominators, provenance and reportability gates.**
**M4.2.2 (0.4.4)** withholds whole-target precise/family fractions when any
prepared pair has copy- or state-dependent product observability. Safe mixed
read lengths and independently qualified copy metrics remain supported. See
[remediation evidence](docs/validation/m422/README.md).

Use the [M4 Python API and measurement contracts](docs/m4-metrics.md), including
the target all-read native/precise metrics and separately labelled confident-copy
metrics. See [M4 evidence](docs/validation/m4/README.md) for qualification and
reproduction. M5 provides the statistical layer described above; M6 provides the presentation layer. Automated biological
interpretation remains future work. The milestone history below describes the boundaries M4 uses.

A local, reproducible prime-editing amplicon sequencing pipeline under development
for inline-barcoded samples and multiple target copies/homeologs. The intended
production workflow is barcode demultiplexing → prepared FASTQs → qualified internal copy routing → direct Core PE metrics →
biological statistics → reports.

**Milestones 1–3 implement metadata validation, paired barcode demultiplexing,
completion verification, analysis trimming and external CRISPResso2 diagnostics.**
The actual 2.3.4 synthetic validation found **ROUTING GATE: FAIL**: all 310
informative reads routed correctly, but all 40 deliberately ambiguous or
non-informative reads were forced into individual copies. The same experimental
spacer with a one-base homeolog mismatch was rejected. That default routing
approach remains blocked; M4 uses the subsequent qualified explicit-routing
boundary for copy metrics. These historical milestones do not implement biological statistics or reporting.

**M3.1 adds a separate explicit diagnostic-evidence router. Its qualified synthetic
gate passes: 75/125 pairs confidently assigned, 50 quarantined, zero cross-routes.**
This does not rehabilitate Pooled's default router. Prepared inputs and routed
cohorts are independently verified, and only confident cohorts enter direct
CRISPResso Core analyses. See [M3.1 qualification](docs/m31-routing.md) for scope,
limitations, exact metric denominators and backend alignment attrition.

See [Milestone 3 validation and reproduction](docs/m3-backend-validation.md) and
the [committed synthetic evidence](docs/validation/m3/README.md).

## Install and test

Use Python 3.12 for the tested, pinned development installation below. Package
metadata permits Python >=3.11, but the current NumPy/contourpy lock pins require
3.12; Python 3.11 would need a separately resolved compatible dependency set.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.lock
python -m pip install --no-build-isolation --no-deps -e '.[dev]'
python -m pytest -q
```

EPSPS release qualification requires the [real-data regression](docs/validation/epsps-real/README.md)
in addition to the unit suite. The archived comparison records the barcode, orientation,
two-site and CRISPResso counts. Matching the original experiment metadata and checking
the release candidate against those counts are still required.

## Validate metadata

```sh
peanalyzer validate \
  --samples examples/samples.csv \
  --targets examples/targets.csv \
  --config examples/config.yaml
```

The command emits JSON with counts, warnings and resolved configuration. Exit 0
means structurally valid metadata; exit 2 means invalid input. Warnings do not
certify biological validity. Example sequences are synthetic schema fixtures,
not experimental designs. No CRISPResso installation is needed for validation.

## Demultiplex Hi-TOM reads

```sh
peanalyzer demux \
  --r1 /data/EV_only_1005_R1.fastq.gz \
  --r2 /data/EV_only_1005_R2.fastq.gz \
  --samples examples/ev_only_1005_samples.csv \
  --config examples/qi_hitom_config.yaml \
  --output results/ev_only_1005
```

The default `qi_hitom_v1` profile matches the full 9-nt motifs at offset 0,
independently on R1 and R2. Its catalog contains F1–F12 and RA–RH. Supply
`--barcodes /path/to/catalog.csv` to use a different catalog. The bundled source
is `src/peanalyzer/barcode_sets/qi_hitom_v1.csv` and is included in wheels.

Exact matching is the default. Unexpected valid pairs and ambiguous matches
never enter sample FASTQs. Original header, sequence, plus and quality bytes
are preserved by default; bridge mismatches are QC-only. Each successful run
publishes sample gzip FASTQs, the complete F × R CSV matrix and a JSON summary
with count reconciliation, output hashes and software provenance. A heatmap is
optional convenience output; rendering failures are explicit warnings. The output
directory must be new; unfinished runs stay in a separate `.incomplete-*` directory.

Version 0.2.1 adds case-insensitive filename checks, exclusive file creation and
catalog-aware matching guardrails. Custom catalogs require equal barcode lengths
within each direction; supplied catalogs cannot be extended by a sample sheet.
See [M2.1 hardening and the completion contract](docs/m2-hardening.md). Future
stages must verify that contract before consuming FASTQs.

See [demultiplexing documentation](docs/demultiplexing.md) for the Python API,
custom extraction/trimming, output contracts and manual real-data comparison.
Real FASTQs are not bundled or required by tests. Unexpected valid combinations
are not automatically attributed to PCR chimeras.

[`docs/architecture.md`](docs/architecture.md) defines the CSV/YAML schemas,
package boundaries, version-pinned CRISPResso invocation and output fields,
metric definitions, assumptions and remaining milestones. Models in
`src/peanalyzer/schemas.py` are the executable schema source of truth.

The precise metric is **precise full-amplicon intended PE**, distinct
from all reads assigned to a PE reference or unmodified in a quantification
window. CRISPRessoPooled's default Bowtie2 routing does not guarantee unambiguous
homeolog assignment; a validated routing gate is required before copy estimates.

M4 is ready for independent audit after its documented validation. Guide-mismatched
backend representations and unsupported copy geometry remain blocked. Copy
metrics are routing-conditioned; target metrics use all eligible prepared pairs.
No biological interpretation or statistical reporting is implied.
Work is developed on feature branches and integrated into `main`
only after review. Research use; biological definitions require experiment-specific
confirmation.

## Local analysis setup (M11A)

**M11A validates and previews analyses but does not execute them.** Choose
**New Analysis** for Samples → Mode → Target → Configuration → Review, or
**Open Existing Analysis** for the verified result viewer. Register paired-pool
FASTQs with the browser file picker or repeatable `--setup-fastq PATH`, M2 archives with `--setup-demux PATH`,
and optional output parents with `--setup-output-root PATH`. File selections use
opaque local capabilities. Drafts are ephemeral; no scientific workspace is
created. See [the setup contract and execution boundary](docs/m11-analysis-setup.md).

## Local verified-result viewer (M10)

The optional React/FastAPI viewer opens existing completed PE and nuclease
workspaces after authoritative verification. It is read-only and does not run
scientific stages. See [installation, launch and verification boundaries](docs/m10-viewer.md).

## Run and recover local analyses (M11B/M11C)

A configured qualified Linux/WSL runtime enables Review → Run → progress →
verified results. **Recover Analysis** inspects an incomplete workspace before
any execution. Register it with `--recover-workspace PATH`, or select **Inspect
Recovery** after cancellation/failure. Resume reuses verified stages; advanced
force requires the exact backend preview and explicit confirmation. One inherited
host/account lease protects both run and recovery across server death. See
[M11B lifecycle](docs/m11b-run-lifecycle.md) and [M11C recovery and containment](docs/m11c-recovery.md).
