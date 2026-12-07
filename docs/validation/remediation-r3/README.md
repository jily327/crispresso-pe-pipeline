# Round 3 remediation: native backend isolation (Claude)

Branch `fix/v1.1.0-r3-native-isolation`, created from the audited publication revision
`abbae9a5fd8a31333e15eb2ad9eb3e1034db0cb1`. Gemini's branch and PR #17 are not modified, and nothing is merged.
**This is not a release qualification.** See [Pending](#10-pending-and-out-of-scope) and
[`qualification.json`](qualification.json) for what is fresh, historical and pending.

- [`LEDGER.md`](LEDGER.md): the development and failure ledger, including my own errors.
- [`qualification.json`](qualification.json): the source-bound evidence contract (R3-05).
- [`skipped-tests.json`](skipped-tests.json): the skip inventory for the frozen-source full run.
- [`evidence/`](evidence/): before/after probe outputs and call traces, plus the scripts that produced them. Scratch paths are replaced by `$SCRATCH`.

## 1. R3 remediation matrix

| ID | Severity | Status | Change | Regression tests | Before → after (evidence) |
|---|---|---|---|---|---|
| R3-02 | MEDIUM | **FIXED** | Native verification is split from the supplementary computations. Each supplementary failure is recorded in `anchor_evidence.supplementary_failures` and withholds only the measurements that depend on it | `test_r3_native_isolation.py` (19) | `insertion_products` fault: native BLOCKED `BACKEND_OUTPUT_MALFORMED` → **REPORTABLE 30/105**. `prepared_products` fault: native BLOCKED `PREPARED_INPUT_VERIFICATION_FAILED` → **REPORTABLE 30/105**, with `total_precise_pe` BLOCKED `RAW_PAIR_CLASSIFICATION_FAILED` ([evidence](evidence/r3-02_r3-04_audit_probe_old_vs_new.txt)) |
| R3-02 (profiles) | — | **ADDED** (opt-in) | `analysis_profile`: `advanced` (the default; unchanged) or `standard` (CRISPResso-native only) | `test_r3_native_isolation.py`, `test_r3_profile_workflow.py` (6) | Call trace: in standard, 0 raw-pair, observability, routing or product-evidence calls ([trace](evidence/r3-02_callgraph_trace.json)) |
| R3-01 | MEDIUM | **TESTED** (no code change) | Regression test for the `20479cf→1b8f50d` full-template copy change, on the 150-nt / 240-bp fixture, with a projection test | `test_r3_haplotype_marker_quality.py` (8) | 20479cf: full-template copy1/copy2/unresolved = 0/0/100. 1b8f50d: 50/50/0. The test **fails at 20479cf** and passes at abbae9a and on this branch ([evidence](evidence/r3-01_counts.txt), [cross-revision](evidence/r3-01_cross_revision.txt)) |
| R3-03 | LOW | **FIXED** | `collect_parity.py`: a required `--expected-inventory`, eight new rejections, transactional publication and separate failed-attempt diagnostics | `test_r3_collect_parity.py` (24) | See §6 |
| R3-04 | LOW | **FIXED** | Native M4 authority for export rows is bound to the recorded run identity (`comparator/*`, `copies/*`), not only to the inferred mode | `test_r3_native_isolation.py::test_r3_04_*` | Legacy-format record: 30/105 REPORTABLE → **BLOCKED**, fraction withheld, raw counts kept as an observation |
| R3-06 | LOW | **DOCUMENTED + TESTED** (no code change) | Contract for non-unique insertion boundaries (§7) | `test_r3_insertion_junction_contract.py` (3) | `insertion_products('AAA','AAAA',{},[])`: `None` (before 2a60f8c) → categorised with `junction_microhomology_bp=3` |
| R3-05 | MEDIUM | **CONTRACT ADDED; qualification PENDING** | Evidence is bound to source in `qualification.json`. Historical results are labelled historical | — | The 37 browser PASS results stay bound to `20479cf`. They are not claimed for this revision |
| R3-07 | INFO | Not changed | Dead `biological_analysis_eligible` exclusion and Docker-test disclosure | — | Out of this change's scope. Recorded only |

## 2. Before/after architecture

```
BEFORE (abbae9a) collect_metrics                       AFTER (this branch)
try:                                                   try:                      ── native precondition
  verify_analysis_output                                 verify_analysis_output
  prepared_products        ─┐ any failure ⇒             backend_merge_reason_counts (length-only gate)
  population_observability ─┤ PREPARED_INPUT_          except → PREPARED_INPUT_VERIFICATION_FAILED (global)
  (merge gate from here)    │ VERIFICATION_FAILED      if advanced:
except → global block ──────┘ (native + exact +           try prepared_products  except → RAW_PAIR_CLASSIFICATION_FAILED (exact only)
                               routing withdrawn)          try population_observability except → OBSERVABILITY_ANALYSIS_FAILED (exact only;
                                                               merge gate kept from the length-only function)
load_backend (anchors + copies):                       load_backend:
  parse_child → insertion_products (raise ⇒              parse_child → insertion_products isolated
     BACKEND_OUTPUT_MALFORMED, anchor fails)               (ALLELE_INSERTION_INTERPRETATION_FAILED, recorded)
  aligned_products / reconciliation (raise ⇒            aligned_products isolated → copy precise only
     anchor or copy fails)                                 (ALIGNED_PRODUCT_INTERPRETATION_FAILED /
                                                            BACKEND_PRODUCT_RECONCILIATION_FAILED); skipped for anchors in standard
run_metrics → write_workflow_sites (raise ⇒            write_workflow_sites isolated (SITE_ANALYSIS_FAILED);
  no result.json)                                        partial unbound site documents removed; not run in standard
```

**What this is not.** This change does not simplify the architecture. The production source grows by +286/−51 lines (net +235) across 7 modules, and no module is removed. Two things changed:

- the failure domains are separated;
- an opt-in execution profile now skips the supplementary computations.

The default (advanced) execution path, plan identity and outputs are unchanged. On the archive fixture, the normal-path outputs are byte-identical between abbae9a and this branch: `result.json`, `native_runs.json`, and `measurements.json`, `.tsv` and `.html` ([evidence](evidence/normal_path_fixed_abbae9a5.json) vs [new](evidence/normal_path_fixed_new.json); only `git_dirty` is masked; both runs report `git_commit` abbae9a because the change was uncommitted, so the code difference shows only in `git_dirty`).

### Profiles

| | standard | advanced (default) |
|---|---|---|
| Scope | `precise_edit` only (nuclease: `INVALID_OPTIONS`) | All modes |
| Executed | Native comparator anchors; the conventional multi-reference panel for multi-copy targets; the length-only merge gate | Standard, plus raw-pair reconstruction, observability, copy routing, copy Core, extension alleles, two-site analysis and tolerance policies |
| Not requested | `total_precise_pe`, copy metrics: `NOT_ASSESSABLE ADVANCED_ANALYSIS_NOT_REQUESTED` | — |
| Routing stage | `SKIPPED_SCIENTIFIC_GATE` + `profile_gate.json`, reason `ADVANCED_ANALYSIS_NOT_REQUESTED` | Unchanged |
| Plan | `normalized_options.analysis_profile = "standard"` | Key absent: plan identity unchanged |
| Interfaces | CLI `--analysis-profile`; Python `analysis_profile=` | — |

**Retained dependencies that cannot safely be removed:**

1. The **pinned-backend merge gate** (`STATE_/COPY_DEPENDENT_BACKEND_MERGEABILITY`) is a native eligibility gate, so it stays in both profiles. It now comes from the mate lengths alone (`backend_merge_reason_counts`). That is provably equal to the observability field (`len(R1)+len(R2)-len(state)` is orientation-invariant), and it is tested for equality on both the archive and a population that triggers both reasons. It reads the prepared FASTQs once without reconstruction.
2. **Allele-table interpretations inside `parse_child`** run in both profiles: `exact_haplotypes` and `insertion_products`. `parse_child` is shared with the execution-time runners. These are derived from CRISPResso's own allele table, not from raw pairs, and their failure is isolated.
3. **Copy Core execution failures in advanced** still fail the metrics stage through `execution_failures.json`. This is unchanged on purpose: a failed CRISPResso execution is a backend failure, not an interpretation failure. The completed native outputs stay in the retained attempt. The standard profile has no copy Core runs.
4. **Reuse of `SKIPPED_SCIENTIFIC_GATE`** for the standard routing stage. A new status literal would affect the models, recovery and GUI. The skip is distinguished by its reason code and by `profile_gate.json`, never by `scientific_gate.json`.
5. **No GUI control**: the setup UI does not expose the profile. GUI jobs keep the advanced profile.

## 3. Call-path verification

- **Instrumented trace** (`sys.setprofile` over `peanalyzer.*`): [`evidence/r3-02_callgraph_trace.json`](evidence/r3-02_callgraph_trace.json).

  | Call | advanced | standard |
  |---|---|---|
  | `assess_pair` | 250 | 0 |
  | `oriented_pair` | 450 | 0 |
  | `population_observability` | 3 | 0 |
  | `prepared_products` | 1 | 0 |
  | `aligned_products` | 4 | 0 |
  | `verify_routing_output` | 1 | 0 |
  | `copy_routing_eligibility` | 1 | 0 |
  | `parse_child` | 4 | 2 (anchors only) |
- **Fault injection with escaping sentinels** (`BaseException` subclasses that the isolation handlers cannot swallow): `test_standard_profile_call_graph_and_native_equivalence`, `test_standard_profile_run_metrics_executes_only_native_runs`, and `test_standard_profile_workflow_never_routes` (where `route_analysis` fails the test).
- **The instrumentation found a real defect during development.** Standard-profile anchors still called `aligned_products`. It is fixed, and the entry is in [LEDGER.md](LEDGER.md).

## 4. Isolation evidence (R3-02)

All runs use the committed CRISPResso 2.3.4 archive (`test_m4.archive`; offline rehydration, no new execution). Native target 30/105 and exact 20/55.

| Injected failure | Native target | `total_precise_pe` | Copy native | Copy precise | Recorded reason |
|---|---|---|---|---|---|
| `insertion_products` | 30/105 REPORTABLE | 20/55 | 18/42, 12/28 | 12/30, 8/20 | `ALLELE_INSERTION_INTERPRETATION_FAILED` (×4) |
| `prepared_products` | 30/105 | BLOCKED `RAW_PAIR_CLASSIFICATION_FAILED` | unchanged | unchanged | `RAW_PAIR_CLASSIFICATION_FAILED` |
| `prepared_products` count mismatch | 30/105 | BLOCKED `RAW_PAIR_CLASSIFICATION_FAILED` | unchanged | unchanged | detail recorded |
| `population_observability` | 30/105; merge gate kept | BLOCKED `OBSERVABILITY_ANALYSIS_FAILED` | unchanged | BLOCKED `OBSERVABILITY_ANALYSIS_FAILED` | ×3 |
| `aligned_products` | 30/105 | 20/55 | unchanged | BLOCKED `ALIGNED_PRODUCT_INTERPRETATION_FAILED` | ×4 |
| product/native reconciliation mismatch | 30/105 | 20/55 | unchanged | BLOCKED `BACKEND_PRODUCT_RECONCILIATION_FAILED` | Both integer sets recorded |
| `prepared_evidence`, `aligned_evidence` | 30/105 | 20/55 | unchanged | unchanged | `*_PRODUCT_EVIDENCE_FAILED` |
| `write_workflow_sites` | 30/105, `result.json` published | 20/55 | unchanged | unchanged | `SITE_ANALYSIS_FAILED`; partial site document removed |
| Genuine truncated prepared FASTQ (control) | **BLOCKED `PREPARED_INPUT_VERIFICATION_FAILED`** | — | — | — | No supplementary note |

The measurement catalog keeps the native rows with their numeric values. It adds a QC row, `Supplementary measurement unavailable`, that names the reason code.

## 5. Measurement definitions

- No definition changed. `total_precise_pe` is still the raw-pair canonical exact measurement. When raw-pair classification fails it is withheld (BLOCKED), never replaced by the allele-derived value.
- Native, allele-derived (DERIVED), raw-pair (INDEPENDENT) and qualified interpretations stay in separate catalog groups.

## 6. Collector adversarial results (R3-03)

| Case | abbae9a | This branch |
|---|---|---|
| Zero-integer PASS receipt | accepted | **rejected** |
| Direct output hash equals the managed one (self-comparison) | accepted | **rejected** |
| Standalone output reused across receipts or cases | accepted | **rejected** |
| Receipt not bound to exactly one retained `CRISPResso2_info.json` | not checked | **rejected** |
| Receipts swapped between declared locations | accepted | **rejected** (declared inventory) |
| Declared execution failed or missing in the managed workspace | silently excluded | **rejected** |
| Receipt for an undeclared execution | accepted if bound | **rejected** |
| Sample, target, population or pair identity mismatch | not checked | **rejected** |
| Inconsistent `difference`, boolean or repeated fields | not checked | **rejected** |
| Missing, duplicate, unbound, contradictory or tampered receipts | rejected | rejected |
| Distinct executions with identical integers | accepted | **accepted** (positive test) |
| Honest FAIL receipt | accepted | accepted, published as FAIL |
| CLI failure | partial `integer-parity.tsv` left behind | Nothing published; `<output>.failed-attempt-*.json` written separately; an existing output is never overwritten |

[`evidence/r3-03_audit_probe_identity_old_vs_new.txt`](evidence/r3-03_audit_probe_identity_old_vs_new.txt) is the audit probe with identity fields added. Its last line confirms the gap closed only through the declared inventory: called without an inventory, the historical `records()` API still accepts swapped receipts and silently excludes failed runs. The CLI now requires `--expected-inventory` for that reason. The historical `records()` signature is kept so that the existing Round 2 test is not changed.

The parity evidence published in Round 2 was produced by the old collector. It has **not** been regenerated, because no managed workspaces or Docker are available. It remains historical.

## 7. Contract changes

1. **Supplementary failures** (new, optional key `anchor_evidence.supplementary_failures`). It is keyed by computation (`prepared_products`, `population_observability`, `prepared_evidence`, `anchors/<copy>/<computation>`, `copies/<copy>/<computation>`, `intended_sites`). Each entry is `{reason_code, error_type, detail}`; reconciliation entries carry both integer sets instead. It is absent on the normal path.
2. **Reason codes** (new):
   - `RAW_PAIR_CLASSIFICATION_FAILED`
   - `RAW_PAIR_PRODUCT_EVIDENCE_FAILED`
   - `OBSERVABILITY_ANALYSIS_FAILED`
   - `ALLELE_INSERTION_INTERPRETATION_FAILED`
   - `ALIGNED_PRODUCT_INTERPRETATION_FAILED`
   - `ALIGNED_PRODUCT_EVIDENCE_FAILED`
   - `SITE_ANALYSIS_FAILED`
   - `ADVANCED_ANALYSIS_NOT_REQUESTED`

   `BACKEND_PRODUCT_RECONCILIATION_FAILED` now withholds copy precise only.
3. **Changed attribution.** A failure of, or count mismatch from, `prepared_products` was `PREPARED_INPUT_VERIFICATION_FAILED` (global). It is now `RAW_PAIR_CLASSIFICATION_FAILED` (exact only). Genuine input-verification failures are unchanged.
4. **Status mapping.** `metric()` maps the sole reason `ADVANCED_ANALYSIS_NOT_REQUESTED` to `NOT_ASSESSABLE`. Any other reason alongside it still blocks.
5. **Observability fallback.** `anchor_evidence.observability.<scope>` may be `{status: SUPPLEMENTARY_FAILED | NOT_REQUESTED, backend_reason_counts, ...}`.
6. **R3-04.** For `comparator/*` and `copies/*` runs, native export rows follow M4 eligibility whatever the inferred `mode`. This is reachable only for legacy-format records. Measurement exports postdate `native_reference` recording, so no published catalog changes. The byte checks in §2 show it.
7. **R3-06** (2a60f8c; documented here, unchanged): `insertion_products` handles insertions whose boundary is not unique as follows.
   - It categorises them and records `candidate_boundaries` and `junction_microhomology_bp`. Exact WT and exact intended products do not depend on the boundary.
   - Any other full allele is labelled only if every candidate boundary agrees; otherwise it is `unresolved_aligned`.
   - Edits that need multiple edit regions still return `None`. These are supplementary interpretations only.
8. **Workflow.** There is a new optional plan option and stage parameter, `analysis_profile`, and `profile_gate.json` (`analysis-profile-v1`). Metrics verification:
   - rejects a mismatch between the plan's profile and the result's profile (`METRICS_PROFILE_MISMATCH`);
   - requires that no site document exists when sites were not requested or failed (`SITE_MEASUREMENT_STATE_MISMATCH`).

## 8. Tests and skip inventory

Full default suite, run once after the source was frozen at `661d1b9`: **2,317 tests, 2,190 passed, 127 skipped, 0 failed, 0 errors**. For comparison, Round 2 had 2,257 tests: 2,130 passed and 127 skipped, so the skip count is unchanged. Frontend: Vitest 66/66 and `tsc --noEmit` exit 0; the frontend source is unchanged. The package was built from a clean worktree: `package_code_sha256` `0b6b0063…df088`, and 122/122 wheel entries are byte-identical to source. All of this is in [`qualification.json`](qualification.json) under `fresh`. The skip inventory is in [`skipped-tests.json`](skipped-tests.json): Docker, real-backend, Chromium and other opt-in tests skip here because no Docker daemon, CRISPResso executable or browser fixtures are available. No assertion in an existing test was modified or weakened. The five new test files add 60 tests.

## 9. Ledger

See [LEDGER.md](LEDGER.md).

## 10. Pending and out of scope

**Pending.** Each of these must run against the integrated final revision before any release claim:

- genuine CRISPResso 2.3.4 managed workflows (opt-in integration suites);
- fresh standalone replays collected with the hardened collector and a declared inventory;
- Chromium E2E (the 37 browser cases);
- Docker runtime integrations;
- real experimental FASTQs (EPSPS, ALSW, ALSP P193S, NbPDS);
- Windows/WSL/Docker Desktop deployment;
- a GUI control for the profile, if one is wanted.

**Out of scope:** biological design, experimental optimisation, efficacy assessment, and whether the standard profile is scientifically sufficient for any particular study.
