# Packaging addendum (2026-11-25, written after 21:18Z)

Re-examining every artifact for packaging exposed the errors and clarifications below. They
are recorded here instead of being edited into FINAL_AUDIT_REPORT.md, which stays as delivered.
None of them changes a verdict, a severity or the release recommendation.

## 1. Errors in my earlier statements

| # | Original statement | Correction | Evidence |
|---|---|---|---|
| E1 | v1.0.1 engagement chat: "Across 192 random designs I scanned, about 14% of the ones `geometry()` passed were selective" | The scan covers **540** designs (4 edit types x 3 random sequences x 45 sites). **219** pass `geometry()` and **22** of those are state-selective: **10.0%**. The raw tallies were always correct; my summary arithmetic was wrong. | `06_results/SESSION_CONSOLE_TRANSCRIPTS.md` B2; `08_reexecution_at_packaging/exp_scan_on_candidate.stdout.txt` |
| E2 | Final report, section 4: the "scan across random designs" is listed among tests run in the v1.1 audit | The scan was run on the **baseline** (2026-11-17) and was not re-run on the candidate during the audit. It has now been re-run on candidate 2f567b8 at packaging time, with output **identical** to the baseline run. F-01 itself was reproduced on the candidate during the audit (end-to-end, A6). | `08_reexecution_at_packaging/exp_scan_on_candidate.stdout.txt`, `exp_insertion_routing_on_candidate.stdout.txt` |
| E3 | Final report, F-01: "For an insertion just before position 123" | More precisely: a 10-nt insertion at WT position 116, so a 123-nt R1 ends 7 nt inside the inserted sequence. | `02_probe/exp_e2e_routing.py` (SITE = 116) |

## 2. Flaws in audit scripts (originals preserved unmodified)

| Script | Flaw | Correct reading |
|---|---|---|
| `02_probe/orient.py` (line 31) | Prints `ASYMMETRIC` whenever WT and PE receive *different* canonical classes. For a correct classifier that is always the case (WT -> `exact_WT`, PE -> `exact_PE`), so the label flags expected behaviour. | The substantive result is the tally: normal and swapped mate order give identical counts (298 correct + 2 symmetrically unassessable each). The ledger conclusion "symmetric & swap-invariant, NEGATIVE" holds. |
| `02_probe/sites_oracle.py` (line 28 of the composition table) | The `ab_lowq` row sets `mb=None` (exclude from the site-B marginal), but its low quality is applied only at site **A**. The script therefore prints the auditor's wrong expectation for site B (60/110). | The correct independent expectation is (60+10)/(110+10) = **70/120**, which equals the observed value. This is the correction already recorded in LEDGER.md ("my site-B expectation was wrong, corrected"); the script file was never updated. |
| `02_probe/nuc_oracle.py` | Incomplete earlier-session attempt: hand-built rows lack required model fields and the run raises `AttributeError`. | Superseded by `02_probe/nuc_oracle2.py` (real `Allele` rows; matches hand truth). |

## 3. Clarification of `sites_copies.py` output at 240 nt

Site calls give c1 AB = 30 while full-template c1 AB = 20. This is consistent with the script's
truth table: c1 has 20 clean AB molecules plus 10 AB molecules carrying a deletion (`c1_ab_delmarker`).
Site calls correctly attribute all 30 to c1; the 10 deletion products correctly fail exact
full-template matching. At 123 nt, zero pairs are assessable (fail-closed scope limit).

## 4. Determinism of the packaging-time re-execution

Re-executed fixtures were compared with the preserved originals:
- Input FASTQs and all demultiplexed sample FASTQs: byte-identical.
- Routing cohort FASTQs (run_f01): decompressed content identical (gzip headers differ by timestamp).
- `routing_manifest.json`, `analysis_manifest.json`, `demux_summary.json`: identical after removing
  time, path, hash and size fields.

## 5. Housekeeping actions taken during the audit (disclosed)

- Session 2 created and then removed two duplicate git worktrees (`scratchpad/cand`, `scratchpad/base`;
  clean checkouts of the two commits, no audit data) and a 5-line duplicate `scratchpad/LEDGER.md`
  whose content was superseded by `audit/LEDGER.md`.
- Session 2 terminated its own redundant full-suite rerun (`05_test_logs/cand-fullsuite-run2.log`,
  exit 143). Test totals come from `05_test_logs/cand-fullsuite.log`.
