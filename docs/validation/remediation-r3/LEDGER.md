# Round 3 remediation — development and failure ledger (Claude)

Branch `fix/v1.1.0-r3-native-isolation`, created from audited publication revision
`abbae9a5fd8a31333e15eb2ad9eb3e1034db0cb1` (production identical to `1b8f50d3fc535d60ec9bf15d4b3256c3d1afa952`).
Gemini's branch `feat/v1.1.0-crispresso2-first-remediation` and PR #17 (`feat/v1.1.0-scientific-analysis-upgrade`)
are not modified. Nothing is merged. Docker is unavailable in this environment (no fresh CRISPResso execution).

Entries are appended in chronological order, including failed attempts and rejected designs.

## 2026-11-30 Intake
- Remote verified: Gemini branch = abbae9a, PR #17 branch = 8e9bf2e, target branch absent before creation.
- Baseline focused tests on abbae9a: 81 passed (test_r2_scientific_remediation, test_m4, test_insertion_products, test_m42).
- Facts established before design:
  - `population_observability().backend_reason_counts` depends only on `len(R1)+len(R2)-len(reference)`
    (`state_geometry.backend_merge_states`), so an orientation-independent length-only function is exactly equivalent.
  - The only consumers of `anchor_evidence['observability'][...]` read `backend_reason_counts`.
  - Comparator execution records include `native_reference` since 2f567b8, so workspaces that carry
    measurement exports are unaffected by an R3-04 gate keyed on Prime-edited reference counts.
  - Metrics-stage verification does not recompute M4; it re-derives native inventory and measurement exports.
- Design decision (minimal change): implement the standard/advanced split at the M4 API (`collect_metrics`,
  `run_metrics`) and pass it through the workflow only when explicitly requested. When the option is absent the plan,
  stage parameters and outputs are byte-identical to the previous behaviour (advanced), so historical workspaces and
  existing qualification remain valid. A new stage status literal was rejected (it would ripple through models,
  recovery and GUI); a standard-profile routing stage reuses `SKIPPED_SCIENTIFIC_GATE` with the distinct reason
  `ADVANCED_ANALYSIS_NOT_REQUESTED` and its own `profile_gate.json`.

## 2026-11-30 R3-02 implementation
- `backend/metrics.py`: `insertion_products` wrapped inside `parse_child`; a failure is recorded under
  `supplementary_failures.insertion_products` (`ALLELE_INSERTION_INTERPRETATION_FAILED`). This also protects the
  execution-time runners (comparator/Core call `parse_child` before writing `metrics.json`).
- `observability.py`: `backend_merge_reason_counts` (length-only native merge gate).
- `metrics/production.py`: prepared-input block split (verification + merge gate / raw-pair / observability);
  `load_backend` isolates aligned-product interpretation and reconciliation; copy loop isolates observability;
  evidence builders isolated; `run_metrics` isolates `write_workflow_sites`.
- Rejected design: catching only `(OSError, ValueError, KeyError, TypeError)` in the new handlers. The audit fault
  was a `ValueError`, but an interpretation defect of any type (e.g. `IndexError`, `AttributeError`) would again
  withdraw native results. Handlers catch `Exception` and record the type and message; `BaseException`
  (interrupts) still propagates. Devil's advocate: this can hide programming errors in supplementary code. Mitigation:
  the failure is never silent (result JSON, QC catalog row, reason code on the dependent measurement).
- Rejected design: deriving the merge gate from `population_observability` with a fallback only on failure. It
  would keep raw-pair code on the native path in the standard profile. The length-only function is used in both
  profiles, and advanced additionally asserts equality with observability (mismatch is a recorded supplementary failure).
- Note on `CONTRADICTORY_EXACT_CLASSIFICATION`: it stays global in advanced (not redefined). An observed WT/PE
  identity collision implies `wt(copy A) == pe(copy B)`, which `contradictory_products()` already blocks globally in
  both profiles, so the standard profile does not lose this gate.

## 2026-11-30 Profiles
- `analysis_profile` added to `collect_metrics`, `run_metrics`, `write_empty_control`, `build_workflow_plan`, the
  routing/metrics stages, and the CLI (`--analysis-profile`). Absent/`advanced` leaves plan identity unchanged
  (tested: `build_workflow_plan(**o) == build_workflow_plan(**o, analysis_profile='advanced')`).
- Rejected: standard profile for `indel_nuclease` (its M7 pipeline has no comparable split); `INVALID_OPTIONS`.
- Rejected: standard profile accepting tolerance policies (they re-aggregate raw-pair product evidence).

## 2026-11-30 Failures and corrections during development (my own)
1. **Call-graph defect found by instrumentation**: standard-profile anchors still called `aligned_products`
   (result discarded for anchors). Caught by the `NotCalled` sentinel test; fixed by `products_requested=advanced`.
2. **Fixture error (R3-01 test)**: my first low-quality fixture placed the R2 low-quality base outside the 150-nt
   R2 mate. The test's own precondition guard failed (`fixture must place the low-quality base inside the stated
   mate`); fixed by choosing the last copy-differing marker base for R2. The guard was kept.
3. **Placeholder assertions**: the first draft of `test_r3_native_isolation.py` contained two meaningless
   assertions (an always-true conditional, and an `or` that could never fail). Both were replaced with exact
   checks (catalog numerator/denominator equal to the native run counts; 30/105) before the first run.
4. **Collector**: `write_failure` did not create the output parent, so the failure path raised
   `FileNotFoundError` instead of writing diagnostics; caught by the CLI failure test and fixed. A duplicate
   receipt copy sorted before its original and was rejected with a location message rather than "Duplicate";
   the message was clarified and an undeclared-mode duplicate test added.
5. **Byte comparison**: my first normal-path comparison used two separately generated fixtures and reported
   different hashes. The differences were fixture lineage hashes (absolute temporary paths in manifests) and
   `git_dirty`, not code. Re-run against one fixed archive: byte-identical. Both runs are kept in the evidence.
6. **Audit probe reuse**: the Round 3 collector probe's synthetic trees lack sample/target/population fields, so
   every case was masked by the new identity check (uninformative). A derived probe that only adds the identity
   fields is published next to the original; the original is unchanged.

## 2026-11-30 Environment limits
- Docker daemon: not available (`/var/run/docker.sock` absent). Not repaired (instruction). No CRISPResso execution,
  standalone replay or Docker integration ran in this environment.
- Chromium E2E: not run (needs genuine-backend fixtures). The 37 PASS results remain bound to `20479cf`.
- Frontend: `npm ci` (registry), Vitest and `tsc --noEmit` ran. Frontend source is unchanged on this branch, so
  these are regression checks only.

## 2026-11-30 Development full-suite run (pre-freeze, not qualification)
- Result: 2,128 passed, 127 skipped, 1 failed, 1 error (19 min). Both non-passes were investigated:
  - ERROR `test_desktop_remediation.py::test_exclusions_never_hide_unknowns_...[unknown.xlsx-file]`:
    `SOFTWARE_CHANGED ... package identity changed during execution`. Cause: I edited `src/` while that run was in
    progress, and the workflow correctly detected the package hash change. Self-inflicted; not a defect.
  - FAILED `test_m11c1_process.py::test_containment_fault_retains_lease_until_positive_proof[pidfd_open]`:
    `int('')` reading `detached-pid` immediately after it appeared (a read-before-write race in the test under load).
  - Both pass in isolation on the same code (17/17). Neither test was modified. The frozen-source run below is the
    only full run used as evidence.
- Focused related suites on the current code: 820 passed, 1 skipped (requires CRISPResso).

## 2026-11-30 Source freeze and fresh evidence
- Source frozen at `661d1b9fb9f0abddf7b57e82ecc1e255c6e4ee43`; no `src/` or `tests/` change after it.
- Full default suite once: 2,317 tests, 2,190 passed, 127 skipped (all genuine-backend/Docker opt-in; inventory in
  `skipped-tests.json`), 0 failed, 0 errors, 19 min. The JUnit file is retained locally; only its SHA-256 is
  published (it records the container hostname).
- `package_code_sha256` = `0b6b006378b7700376066eb86e00ca8a7389168c2539982781ae64c5e36df088` (method:
  `peanalyzer.workflow.software_identity()`), equal in the clean build worktree and the test checkout. Wheel and
  sdist built with `pyproject-build --no-isolation`; 122/122 non-dist-info wheel entries byte-identical to source.
  Wheel reproducibility across builds was not tested.
- Frontend after freeze: Vitest 66/66, `tsc --noEmit` exit 0.
- The evidence commit that follows changes only `docs/validation/remediation-r3/`.
