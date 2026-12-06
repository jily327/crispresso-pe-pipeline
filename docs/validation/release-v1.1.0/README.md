# Release Qualification — PEAnalyzer v1.1.0 (CRISPResso2-First)

- **Branch**: `feat/v1.1.0-final-release-qualification` (created directly from Round 3 publication revision `d8a04b12d310de97ce5958c7438bb03f46f7df6c`)
- **Frozen Production Source Revision**: `22de8006bca658887bf7654d0bf9b931dc5c0770`
- **Package Code SHA-256 (`software_identity()`)**: `bcdbbd084a3ea8a0ea923cbb9f57df398a9e5244c7e64de4526b89501bb609b1`
- **Pinned Native Backend**: `pinellolab/crispresso2@sha256:b7e7971a87769aa584d31d21e199a9abca5f641c4f889c2e807cb6324fc8ce0c` (`CRISPResso 2.3.4`)
- **Untouched Historical References**:
  - `main` (`v1.0.1`): `25ce3a990ccef9e2daa8937f0c09023498ef4cb5`
  - PR #17 (`feat/v1.1.0-scientific-analysis-upgrade`): `8e9bf2e7e10752318f84dc8e64530b704ebe665b`
  - Round 2 (`feat/v1.1.0-crispresso2-first-remediation`): `abbae9a5fd8a31333e15eb2ad9eb3e1034db0cb1`
  - Round 3 (`fix/v1.1.0-r3-native-isolation`): `d8a04b12d310de97ce5958c7438bb03f46f7df6c`

---

## 1. Evidence Inventory in This Directory

- [`package.json`](package.json): Frozen wheel (`crispresso_pe_pipeline-1.1.0-py3-none-any.whl`, `436,813` bytes, SHA-256 `edda8757379f5773f28a1d95d3aacf55e233f5788ccf28c0ed41983652d6e3dc`), sdist (`crispresso_pe_pipeline-1.1.0.tar.gz`, `3,564,694` bytes, SHA-256 `961093f813f1ec01a5ddfab8e5ae9aa5cc6842aef82c1072f16ab1c482d706b4`), `package_code_sha256`, and `build-identity.json` (`122/122` wheel/source/installed entries byte-identical).
- [`qualification.json`](qualification.json): `source-bound-evidence-v1` manifest separating `FRESH` evidence executed on `22de8006bca658887bf7654d0bf9b931dc5c0770`, `HISTORICAL` Round 2/3 records (`qualifies_this_revision: false`), and `PENDING` external items.
- [`skipped-tests.json`](skipped-tests.json): `skip-inventory-v1` for the full default Python suite (`2,330` tests: `2,203` passed, `127` opt-in skips, `0` failures, `0` errors).
- [`expected-inventory.json`](expected-inventory.json), [`native-parity.json`](native-parity.json), [`integer-parity.tsv`](integer-parity.tsv), [`direct-parity.xlsx`](direct-parity.xlsx), [`direct-parity.html`](direct-parity.html): `75/75` fresh standalone `CRISPResso 2.3.4` Docker replays across `15` genuine managed workflows (`5,351` matched native integer comparisons across `5,352` TSV lines, `0` differences), validated by the unmodified Round 3 hardened `collect_parity.py --expected-inventory`.
- [`execution-receipts.json`](execution-receipts.json): Per-workflow and per-replay provenance receipts (`0` reused receipts from prior revisions).
- [`profile-comparisons.json`](profile-comparisons.json): Exact Standard-vs-Advanced parity comparisons across PE (forward, reverse, 2-copy F01, 33-bp insertion, 2-substitution `core_sites`) and single-reference Nuclease (`TIGR W2`), plus explicit Standard preflight rejection (`INVALID_OPTIONS`) for RTT-polymorphic PE and multi-copy Nuclease.
- [`callgraph-trace.json`](callgraph-trace.json): `sys.setprofile` traces across all `7` genuine `Standard` workflows proving `forbidden_functions_called == []`.
- [`optin-integration-summary.json`](optin-integration-summary.json): Opt-in genuine `CRISPResso 2.3.4` and Docker runtime containment/recovery suites executed against the installed frozen wheel (`13` suites / `62` tests + `2` `test_gui_integration.py` real backend viewer fixtures = `64` opt-in tests passed, `0` failures).
- [`browser-summary.json`](browser-summary.json): Fresh Chromium E2E qualification across all 4 suites (`viewer`: `21/21`, `run`: `6/6`, `recovery`: `8/8`, `practical`: `3/3` -> **`38/38 PASS`**).
- [`historical-readonly.json`](historical-readonly.json): Read-only compatibility and immutability verification across `10` historical workspaces (`v1.0.1`, `8e9bf2e`, `20479cfa`, `1b8f50d`; `0` byte/mtime mutations).
- [`LEDGER.md`](LEDGER.md): Chronological engineering and failure ledger for this final integration round.

---

## 2. CRISPResso2-First Architecture & Execution Profiles

PEAnalyzer v1.1.0 delegates paired-end merging (`fastp`), Needleman-Wunsch sequence alignment, reference assignment, scaffold incorporation detection, and primary editing quantification to genuine `CRISPResso 2.3.4`, exposing two explicit execution profiles across GUI and CLI:

| Dimension | `Standard — CRISPResso2-based analysis` | `Advanced — CRISPResso2 plus independent verification` |
| --- | --- | --- |
| **Default selection** | Default for newly created supported GUI setups; CLI `--analysis-profile standard` | Default when CLI `--analysis-profile` or saved `plan.json` omits profile (preserving backward compatibility) |
| **Supported modes & panels** | `precise_edit` (single-copy and multi-copy without RTT copy polymorphism) and single-reference `indel_nuclease` (`explicit` and `tigr_tas_v1` `W1`–`W4`) | All `precise_edit` panels (including RTT copy polymorphism) and single-/multi-copy `indel_nuclease` panels |
| **Unsupported Standard cases** | Multi-copy `indel_nuclease` and RTT-polymorphic `precise_edit` fail preflight explicitly (`STANDARD_PROFILE_UNSUPPORTED` / `INVALID_OPTIONS`) without silent profile switching | Supported via flanking-marker reconciliation (`multicopy.py`) and single-WT extension-allele runs (`extension_alleles.py`) |
| **CRISPResso2 runs executed** | Unrouted anchor comparators (`comparator/<copy>`), multi-WT panel (`multi_wt`), aligned two-site panel (`core_sites` when 2 substitutions), or single-reference nuclease (`single_reference`) | All Standard runs plus Phred Q30 copy-routed `copies/<copy>`, `extension_alleles/<copy>`, or multi-copy `native_panel` + `references/<copy>` |
| **Allele-table interpretations** | Pure CRISPResso allele-table interpretations (`exact_haplotypes`, `insertion_products`, `allele_table_categories`, aligned `core_sites`), each fault-isolated so an interpretation error never invalidates native counts | Same fault-isolated allele-table interpretations plus confident-cohort `aligned_products` reconciliation |
| **Custom raw-pair / routing engines** | **Never executed** (`0` calls to `prepared_products`, `population_observability`, `route_analysis`, `route_pair`, `measure_sample`, `mate_call`, `marker_copy`, `full_call`; only the orientation-invariant mate-length merge gate `backend_merge_reason_counts` runs) | Executed in parallel and fault-isolated (`RAW_PAIR_CLASSIFICATION_FAILED`, `OBSERVABILITY_ANALYSIS_FAILED`, `SITE_ANALYSIS_FAILED` withhold only dependent supplementary metrics) |
| **GUI Results presentation** | Native-first `Overview` and `Samples` (`CRISPResso Prime-edited reference fraction` / `Indel fraction`); unrequested `Exact intended PE` is not shown as an error or unavailable warning | Side-by-side native and raw-pair `Exact intended PE`, plus `Copy-specific routed diagnostics` |

---

## 3. Windows 11 + WSL2 + Docker Desktop Installation & Verification Runbook

> [!IMPORTANT]
> Physical Windows 11 + WSL2 + Docker Desktop deployment was **not executed** in this Linux cloud qualification VM and remains `PENDING` (`NOT VERIFIED`) until run on the target workstation using the steps below.

1. **Prerequisites on Windows 11 & WSL2 (Ubuntu 24.04)**:
   - Install Docker Desktop with WSL2 integration enabled for your Ubuntu distribution, and pull the pinned image:
     ```bash
     docker pull pinellolab/crispresso2@sha256:b7e7971a87769aa584d31d21e199a9abca5f641c4f889c2e807cb6324fc8ce0c
     ```
   - Place the release wheel (`crispresso_pe_pipeline-1.1.0-py3-none-any.whl`), `requirements-gui.lock`, and `desktop/` scripts inside your Linux `$HOME` filesystem (avoid running the release virtualenv from `/mnt/c/...`).

2. **Create a Clean Release Directory & Install the Wheel**:
   ```bash
   RELEASE_DIR="$HOME/peanalyzer-releases/v1.1.0"
   mkdir -p "$RELEASE_DIR"
   python3.12 -m venv "$RELEASE_DIR/venv"
   "$RELEASE_DIR/venv/bin/python" -m pip install -r requirements-gui.lock crispresso_pe_pipeline-1.1.0-py3-none-any.whl
   "$RELEASE_DIR/venv/bin/python" -m pip check
   ```

3. **Install the Guarded Runtime Wrapper & Verify Identity**:
   ```bash
   bash desktop/install-runtime.sh "$RELEASE_DIR"
   cp desktop/run-oneclick.sh "$RELEASE_DIR/run-oneclick.sh"
   chmod +x "$RELEASE_DIR/run-oneclick.sh"
   ln -sfn "$RELEASE_DIR" "$HOME/peanalyzer-current"
   "$HOME/peanalyzer-current/bin/CRISPResso" --version
   "$HOME/peanalyzer-current/venv/bin/python" -c "from peanalyzer.workflow import software_identity; print(software_identity().package_code_sha256)"
   ```
   Expected outputs: `CRISPResso 2.3.4` and `bcdbbd084a3ea8a0ea923cbb9f57df398a9e5244c7e64de4526b89501bb609b1`.

4. **Launch One-Click Local Desktop Server**:
   ```bash
   "$HOME/peanalyzer-current/run-oneclick.sh"
   ```
   `run-oneclick.sh` verifies `/var/run/docker.sock` and the guarded `CRISPResso` symlink, launches `peanalyzer.gui` bound to `127.0.0.1`, prints the token-protected local URL, and opens the default Windows browser via `powershell.exe Start-Process` (or allows manual paste if PowerShell interop is disabled).

---

## 4. Pending / Unverified External Scope

- **Private Experimental FASTQ Datasets (`PENDING` / `NOT VERIFIED`)**: Private laboratory FASTQ datasets referenced in historical audits (`EPSPS`, `ALSW`, `ALSP P193S`, `NbPDS Pool1/Pool2`) were not available in this cloud VM and have not been run against `22de8006bca658887bf7654d0bf9b931dc5c0770`.
- **Physical Windows 11 / WSL2 / Docker Desktop Host (`PENDING` / `NOT VERIFIED`)**: Local Linux container-guard, process-safety, and launcher recovery suites (`test_docker_runtime_integration.py`, `test_claude_runtime_integration.py`, `test_m11c_integration.py`, and Playwright `recovery` E2E `8/8 PASS`) were verified on Ubuntu 24.04, while physical Windows host/WSL2 socket and PowerShell browser launch remain to be smoke-tested on target hardware.
