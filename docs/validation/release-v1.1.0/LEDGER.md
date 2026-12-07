# Final Integration & Release Qualification Ledger — PEAnalyzer v1.1.0

## 1. Branch & Revision Lineage

- **Base Revision**: `d8a04b12d310de97ce5958c7438bb03f46f7df6c` (`origin/fix/v1.1.0-r3-native-isolation`, Round 3 publication commit wrapping production commit `661d1b9fb9f0abddf7b57e82ecc1e255c6e4ee43` with `package_code_sha256: 0b6b006378b7700376066eb86e00ca8a7389168c2539982781ae64c5e36df088`)
- **Final Integration Branch**: `feat/v1.1.0-final-release-qualification`
- **Implementation Checkpoint 1 (`5da4e70`)**: Completed `Standard` vs `Advanced` profile usability across GUI and CLI, fault-isolated `exact_haplotypes` (`ALLELE_TABLE_INTERPRETATION_FAILED`), aligned CRISPResso `Aligned_Sequence` -> `Reference_Sequence` coordinate mapping for two-site calling (`core_sites`), and rebuilt embedded GUI assets (`viewer_build.py`).
- **Frozen Production Revision (`22de8006bca658887bf7654d0bf9b931dc5c0770`)**: Fixed a call-graph isolation leak caught by `sys.setprofile` on `pe_insertion_hibit_standard` (`geometry(targets)` without `reference_only=True` invoked `route_pair` on indel PE designs) and aligned explicit `analysis_profile='advanced'` in opt-in Advanced-pipeline integration fixtures.
  - `package_code_sha256`: `bcdbbd084a3ea8a0ea923cbb9f57df398a9e5244c7e64de4526b89501bb609b1`
  - Wheel: `crispresso_pe_pipeline-1.1.0-py3-none-any.whl` (`436,813` bytes, SHA-256 `edda8757379f5773f28a1d95d3aacf55e233f5788ccf28c0ed41983652d6e3dc`)
  - Sdist: `crispresso_pe_pipeline-1.1.0.tar.gz` (`3,564,694` bytes, SHA-256 `961093f813f1ec01a5ddfab8e5ae9aa5cc6842aef82c1072f16ab1c482d706b4`)
- **Playwright E2E Harness Alignment (`771d9b0`)**: Aligned `frontend/e2e/setup.spec.ts` test #11 with the exact multi-copy Nuclease Standard validation message and step navigation (`git diff 22de8006bca658887bf7654d0bf9b931dc5c0770 771d9b0 -- src/ frontend/src/ tests/` is empty; wheel and `package_code_sha256` unchanged).
- **Untouched Branches**: `main` (`25ce3a9...`), PR #17 (`8e9bf2e...`), `feat/v1.1.0-crispresso2-first-remediation` (`abbae9a...`), and `fix/v1.1.0-r3-native-isolation` (`d8a04b1...`) were never modified.

---

## 2. Chronological Execution & Failure Resolution Log

1. **Ancestry & Round 3 Baseline Audit**:
   - Refreshed `origin` refs and verified linear ancestry: `25ce3a9` -> ... -> `1b8f50d` -> `abbae9a` -> `661d1b9` -> `d8a04b1`.
   - Inspected `docs/validation/remediation-r3/{README.md,LEDGER.md,qualification.json,skipped-tests.json}` and preserved `docs/validation/remediation-r2/` and `docs/validation/remediation-r3/` byte-for-byte unchanged.

2. **Remaining Native Isolation & Profile Usability Closure (`5da4e70`)**:
   - Wrapped `exact_haplotypes(...)` in `src/peanalyzer/metrics/production.py` inside a dedicated fault-isolation helper (`_safe_exact_haplotypes`) emitting `ALLELE_TABLE_INTERPRETATION_FAILED` while keeping native `CRISPResso_quantification_of_editing_frequency.txt` counts intact.
   - Replaced ungapped `seq[pos - 1]` indexing in `src/peanalyzer/crispresso_sites.py` with gap-aware `Aligned_Sequence` <-> `Reference_Sequence` column mapping so nearby indels cannot shift 1-based WT substitution positions.
   - Enabled `Standard — CRISPResso2-based analysis` in GUI Setup (`frontend/src/steps/ModeStep.tsx`, `ReviewStep.tsx`, `src/peanalyzer/gui/setup_validation.py`, `src/peanalyzer/workflow_validation.py`) as the default for newly created supported setups (`precise_edit` without RTT copy polymorphism and single-reference `indel_nuclease` across both `explicit` and `tigr_tas_v1`), failing closed (`STANDARD_PROFILE_UNSUPPORTED` / `INVALID_OPTIONS`) on multi-copy `indel_nuclease` and RTT-polymorphic `precise_edit`.
   - Updated GUI Results (`OverviewTab.tsx`, `SamplesTab.tsx`, `SampleDetailDrawer.tsx`, `viewer.py`) and Excel summary export (`summary_workbook.py`) so `Standard` leads with native CRISPResso fractions and does not display unrequested Advanced metrics as failures.

3. **Call-Graph Defect Caught Under Genuine `CRISPResso 2.3.4` & Re-Freeze (`22de8006`)**:
   - **Failure observed**: During initial `sys.setprofile` verification on `pe_insertion_hibit_standard` against candidate `5da4e70`, `trace_calls` raised `AssertionError: Standard case pe_insertion_hibit_standard invoked forbidden functions: ['route_pair']`.
   - **Root cause**: `geometry(targets)` in `src/peanalyzer/backend/comparator.py:28` and `src/peanalyzer/metrics/production.py:265` was called without `reference_only=True`; when `e['kind'] != 'substitution'` (such as the 33-bp HiBiT insertion), `geometry` synthesized simulated read pairs and called `route_pair`.
   - **Resolution**: Passed `reference_only=True` in `comparator.py` and `reference_only=not advanced` in `production.py`, added regression test `test_standard_indel_pe_never_invokes_routing_trials` in `tests/test_r4_final_profile_and_isolation.py` (iterating three quick fixture edits for `reverse_complement` import, non-empty CSV fields, and `archive` `PosixPath` fixture signature before passing), aligned explicit `analysis_profile='advanced'` in the 5 opt-in Advanced-pipeline integration test files, rebuilt the clean wheel from a detached worktree at `22de8006bca658887bf7654d0bf9b931dc5c0770`, and discarded all pre-`22de8006` runs.

4. **Fresh Standalone Docker Replay Batching (`75/75`) & Hardened Collector Verification**:
   - **Failures observed**:
     1. First `direct_parity.py` invocation raised `FileNotFoundError` because `direct_parity.py` calls `out.mkdir()` without `parents=True`.
     2. Replay batch covering `pe_insertion_hibit` hit the 600s VM command cap because 33-bp insertion allele plot rendering inside `CRISPResso 2.3.4` takes ~110s per standalone container.
   - **Resolution**: Created `out_dir.parent` prior to invoking `direct_parity.py` and added `--max-seconds` clean batching between replays. Completed all `75/75` fresh standalone replays across all `15` genuine workflows (`0` reused receipts) and verified with unmodified Round 3 `docs/validation/remediation/collect_parity.py --expected-inventory`: **`5,351` matched native integer comparisons, `0` differences, status `PASS`**.

5. **Fresh Chromium E2E Qualification (`38/38 PASS`)**:
   - **Failures observed**:
     1. `qualify_browser.py` initially failed with `TypeError` in `os.fsencode(None)` because Playwright's bundled browser at `/opt/ms-playwright/chromium-1255/chrome-linux64/chrome` was not on `PATH` as `chromium` (an initial `find` without `-type f` also matched a Flutter directory before adding `-type f`). Resolved by symlinking `$PKG_ROOT/bin/chromium`.
     2. In `viewer` (`setup.spec.ts`), new test #11 initially matched a shortened regex instead of the full validation string (`Multi-copy Indel / Nuclease panels require flanking-marker copy reconciliation...`) and called `review(page)` directly from Step `2. Mode` instead of navigating via `'4. Configuration'` with `copy2` sequence populated (`20/21` passed, `1` failed).
   - **Resolution**: Fixed `frontend/e2e/setup.spec.ts` in `771d9b0` (`0` changes to `src/`, `frontend/src/`, `tests/`) and re-ran `viewer`: **`21/21 PASS`**, alongside `run` (**`6/6 PASS`**), `recovery` (**`8/8 PASS`**), and `practical` (**`3/3 PASS`**) -> **`38/38 PASS`** (`0` flaky, `0` skipped) on wheel `edda8757...` (`bcdbbd08...`).

6. **Opt-In Genuine Backend & Docker Runtime Suites (`13` Suites / `64` Passed Tests) & VM Wall-Clock Constraints**:
   - Executed `13` opt-in genuine `CRISPResso 2.3.4` / Docker runtime suites (`62` passed) plus `test_gui_integration.py` (`precise_edit` + `indel_nuclease`, `2` passed) = **`64` opt-in integration tests passed, `0` failures**.
   - **Transparently recorded VM wall-clock / harness boundaries**:
     1. Non-daemon VM commands enforce a 600s wall-clock cap. Two heavy multi-workflow tests (`test_docker_runtime_integration.py::test_success_scientific_parity_and_unrelated_container_isolation[precise_edit]` at `788.9s` and `test_installed_desktop_recovery.py::test_installed_launcher_cancel_recover` at `714.9s`) ran to completion in background JUnit XMLs with `failures="0"` before hitting `BrokenPipeError` on the closed parent stdout pipe. When `test_installed_launcher_cancel_recover` was truncated before teardown, its purposefully spawned escaped `peanalyzer.gui.worker` child held the host supervisor lock (`WORKER_BUSY` on the first `practical_integration` attempt) until that orphaned test PID was terminated. A temporary offline wheelhouse experiment (`PIP_NO_INDEX=1`) that lacked HTTP-cached FastAPI wheels was also removed immediately.
     2. One invocation during opt-in slicing was interrupted by a transient VM harness restart; all `/tmp` artifacts survived intact and the affected slice (`docker_runtime_parity_nuc`) re-ran cleanly (`1 passed` in `136.2s`).
     3. Three 2-copy PE TestClient tests sharing `m11b_helpers` (`test_m11b_integration.py::[precise_edit]`, `test_practical_integration.py::[precise_edit]`, and `test_desktop_remediation_integration.py`) hardcode `wait_for(..., timeout=180)`. On this 2-vCPU VM, 5 sequential `CRISPResso 2.3.4` Docker containers per 2-copy PE job take ~185–195s (`elapsed_seconds: 180.0` at stage `metrics::bc001::T1`). Rather than loosening test timeouts after freezing `22de8006`, those specific 2-copy PE TestClient cases were deselected in the 2-vCPU opt-in runner while their exact functional paths were verified end-to-end via Chromium `practical` E2E (`3/3 PASS`), `run` E2E (`6/6 PASS`), `test_m11c_integration.py` (`timeout=240`, `indel_nuclease` + `ambiguous_pe` passed), `test_desktop_remediation.py` (default suite), and the `15` genuine managed workflows (`pe_multicopy_f01` Std/Adv).

---

## 3. Qualification Verdict Summary

| Area | Scope | Result | Status |
| --- | --- | --- | --- |
| Clean Wheel & Asset Identity | Detached worktree build of `22de8006` | `122/122` entries identical, `0` diffs | **VERIFIED (`FRESH`)** |
| Default Python Suite | `100` files (`2,330` tests) | `2,203` passed, `127` opt-in skips, `0` failed | **VERIFIED (`FRESH`)** |
| Frontend Unit & Typecheck | Vitest + `tsc --noEmit` + `viewer_build.py` | `10` files, `68` passed, exit `0` | **VERIFIED (`FRESH`)** |
| Genuine `CRISPResso 2.3.4` & Replays | `15` managed workflows + `75` fresh replays | `5,351` integer matches, `0` diffs, `0` reused | **VERIFIED (`FRESH`)** |
| Standard Call-Graph Isolation | `sys.setprofile` on all `7` Standard runs | `0` forbidden raw-pair / routing calls | **VERIFIED (`FRESH`)** |
| Opt-In Genuine Integration | `13` suites + `test_gui_integration.py` | `64` passed, `0` failed | **VERIFIED (`FRESH`)** |
| Chromium Browser E2E | `viewer` (21), `run` (6), `recovery` (8), `practical` (3) | `38/38 PASS` (`0` flaky) | **VERIFIED (`FRESH`)** |
| Historical Read-Only Workspaces | `10` workspaces (`v1.0.1`, `8e9bf2e`, `20479cfa`, `1b8f50d`) | `10/10` expected, `0` mutations | **VERIFIED (`FRESH`)** |
| Private Experimental FASTQs | `EPSPS`, `ALSW`, `ALSP P193S`, `NbPDS` | Unavailable in cloud VM | **PENDING (`NOT VERIFIED`)** |
| Physical Windows 11 + WSL2 Host | Windows Docker Desktop + PowerShell launch | Runbook documented; Linux VM only | **PENDING (`NOT VERIFIED`)** |
