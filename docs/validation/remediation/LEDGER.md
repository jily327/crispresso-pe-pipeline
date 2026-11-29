# Audit remediation record

The baseline is 25ce3a990ccef9e2daa8937f0c09023498ef4cb5. The independent audits refer to 2f567b88628eeb287bacc9febf3b65b3a00bfc7a. PR 17 was OPEN at that SHA on the existing feature branch at intake. The baseline and both supplied audit archives remain unchanged. At intake the release decision was **not qualified** pending integrated validation. The final package decision is recorded in the [remediation report](README.md).

| Audit finding | Independently specified result | Audited observation | Evidence to retain |
|---|---|---|---|
| F-01 | Withhold biased copy efficiency, preserve 50 WT and 50 inserted inputs | 50 WT and no edited pairs retained | Original 123-nt geometry and copy partition |
| SCI-01 | Canonical 0/10 | 5/15 | Five 480-base tandem fragments |
| SCI-02 | A, B and joint denominators 10, 15 and 10 | 15, 15 and 15 | Five gap placements disagree at A |
| SCI-03 | Combined 2/9, copy a 2/6, b 0/3 | 0/7, 0/4 and 0/3 | Original disjoint-window read IDs |
| SCI-04 | One biological replicate at 1/10, SD unavailable | Two replicates, mean 0.50 and pool 91/110 | PCR blank 90/100 in sample QC |
| SCI-05 | Withhold canonical fraction throughout | Canonical blocked, companion exported 5/15 | Matched 154/119 geometry |
| F-02 | Independently derive whole-template truth | 192 comparison cells shared production assess_pair | Historical cells are self-consistency checks |
| F-03, F-04 | Source-bound run-lifecycle and Practical browser tests | Prior lifecycle source unbound, Practical interrupted | Final installed wheel and viewer asset identities required |
| F-05 | Invalid panel rejected before backend | Guard removed and exception widened | Restore meaningful pre-execution guard |
| F-06 | Preserve recognized and unidentified physical bins | AB also reported in 1F, 3D and ?A | Sample source and mechanism unknown |
| F-07 | Enumerate precise compatibility coverage | 185 workspace files plus 8 input files from one synthetic PE workspace | Additional representative read-only checks |

## Runtime and remaining inputs

Independent Docker inspection returned image ID sha256:518eb6dd6672f4edee8ec464b75d7555cf04ca185ce1ca676d7b930bde24655d for the pinned repository digest b7e7971a87769aa584d31d21e199a9abca5f641c4f889c2e807cb6324fc8ce0c. Direct invocation of /CRISPResso2/.pixi/envs/default/bin/CRISPResso in this image returned CRISPResso 2.3.4. Native output alone cannot authenticate historical laboratory metadata.

Historical ALSW reference choice and experimental guide, trimming and sample assignments await original run metadata. Authenticated historical EPSPS native PE, ALSP P193S, NbPDS Pool1/Pool2, and local Windows/WSL/Docker Desktop remain pending.

## Operational history

The first PR metadata query included baseRefOid, unavailable in the installed gh version. The read-only query succeeded with the supported headRefOid, baseRefName and state fields.

Intermediate source snapshot A ran 2,051 Python tests successfully, with 21 failures and 123 skips. It was an in-progress source export. The generated frontend contracts/assets, schema, copy-observability case and scientific export work were still being integrated. Console entry point, installed package version and missing repository imports were also affected by the temporary test harness. The pre-existing simulated anchor test assumed every invocation had a single amplicon. Its updated adapter asserts the new complete population and reference names while preserving the original failure and parity assertions. The policy-validation test now supplies a typed executable and checks both backend launches follow policy validation. The integrated package requires a new suite run.

The first manual SCI02 replay requested an output inside its managed source cell and stopped before execution. Subsequent replay uses a new sibling directory to preserve the original artifacts. Diagnostic extraction on an abbreviated legacy evidence directory could not open its omitted allele ZIP; counts from those fragments were not used. Read-only tests covered a historical two-copy PE workspace, a single-copy nuclease workspace, a multi-copy W2 workspace and a historical two-site PE workspace. The first three verified and preserved their bytes. Verification of the two-site workspace initially detected a discrepancy when the corrected site caller was applied to its stored result. The original caller contract is required for read-only historical verification.

Several parallel agent turns were interrupted by a workspace credit error. The working files and test logs survived. Subsequent turns resumed the individual investigations from those files.

## Installed package and integration checks

The frozen source was built offline from a clean Git archive of 81c21c8. The wheel and source distribution built successfully. The wheel passed clean installation and dependency checks using the offline wheelhouse; all 122 project entries were compared across the built wheel, source and installed package. Matplotlib used a temporary font-cache directory when the install-time probe found the account's default home read-only. Later tests used an explicit writable cache. The standalone wheel installation, CLI version and viewer integrity check succeeded. The source distribution was built and its wheel counterpart checked; independent sdist installation is recorded separately.

The first installed full-suite run overlapped with another account-level scientific worker. It recorded 1,964 passes, 156 failures and 123 skips. Most rejections were WORKER_BUSY or ACTIVE from the supervisor lease. The complete suite was repeated serially from the identical wheel: **2,120 passed, 123 skipped, zero failures**. The separately enabled clean-installed launcher, real Docker cancellation, containment and recovery test passed. The explicit skip list records every opt-in test in that default execution; those rows are not counted as passes. Native scientific fixtures and browser jobs have separately recorded results.

Earlier genuine version probes timed out under simultaneous Docker load in several agent runs. The workers retained their failed attempts, shared a qualification lock and used fresh destinations. No biological thresholds were changed. Browser diagnostics include historical Practical interruption, an old assumption that a native HTML report would be absent, obsolete timeout budgets for report-generating jobs, and a read-only test guard that initially treated verifying existing routing evidence as an attempted new workflow. A dedicated read-only verifier distinguished those calls and retained before/after workspace identity checks. The source identities of harness changes are recorded separately from the installed wheel.

The direct dimer comparison harness initially embedded a slash-containing run ID in a new directory name whose parent did not exist. The fixed invocation used distinct existing parent directories. Both replays then agreed on every scientific integer. No managed artifact was rewritten.

On the user-facing frozen package, all 37 final browser cases passed with zero skips/flakies. The read-only viewer initially rejected an internal verification replay of existing routing evidence; a test-harness change kept every backend and workflow launch forbidden, permitted the verification replay and checked file bytes and mtimes. The final viewer re-ran all 20 cases successfully. The 64 frontend unit tests and TypeScript check passed. Independent installation of the source distribution in a second fresh environment produced the expected CLI version and satisfied pip check.


## Final package after the native retention correction

A post-qualification inspection of the 81c21c8 single- and multi-copy nuclease runners identified unconditional staging cleanup on downstream exceptions. Commit d14a73d added exclusive manifest creation and indexing of retained private native evidence. Commit 2630ec0 preserved native staging outputs and the command and exit status across downstream exceptions. The failure injection tests were added in edf4811. Four concrete post-success failure cases on the corrected wheel retained seven native children. Separate PE and effective-argument rejection tests checked the corresponding evidence boundary. [Nuclease acceptance](nuclease/final-package/README.md) · [PE acceptance](final/prime/README.md)

The full installed-wheel suite returned 2,121 passed and 123 skipped. The initial PR CI run on 771e858 also passed. SCI-04's first focused test invocation used a read-only account home and six recovery-key setup checks failed. A rerun with the writable test account home passed all 19 checks. Parallel agent credit interruptions required collecting completed worker logs after the environment resumed. Headline scientific counts and the original archives were preserved throughout. [Final package results](final/qualification.json) · [Final SCI-04 evidence](roles/2630ec0/README.md)


During cross-build comparison, the compressed file digests initially differed for both mates in two synthetic routed-copy runs (SCI-01 tandem and SCI-05 eligibility). A byte-level comparison established that only the four-byte gzip creation timestamp changed. All FASTQ records, headers, sequences and quality strings were identical after decompression. Each final managed/direct pair used identical compressed bytes. The previous and final digests, timestamps and expanded FASTQ hashes are retained in the [cross-build check](final/cross-build-gzip.json).

The final source completed both real M7 run/resume/analyze regressions and 53 fresh managed and standalone scientific comparisons. The original first-stage direct evidence remains in `integrated/`. Final executed results and their own managed and direct output identities are in `final/`.
