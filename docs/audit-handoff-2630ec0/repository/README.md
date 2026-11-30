# Committed repository evidence

The evidence revision is `8e9bf2e7e10752318f84dc8e64530b704ebe665b`. Its Git tree is `47e47c0bef6410f3e02005aee70819f4ef2eb886`. The remote pull-request head, GitHub commit object and local Git commit agreed at the UTC time recorded in the snapshot. GitHub's recursive tree returned all 2,197 files and matched their paths, modes, byte counts and blob IDs. An independent local Git archive pass matched the SHA-256 of every file. [PR 17](https://github.com/jily327/crispresso-pe-pipeline/pull/17) · [Snapshot and checksums](snapshot.json)

The inventory covers 49,799,629 file bytes and 1,804 unique Git blobs. It includes all 1,880 files in `docs/validation/`, all 109 files in `tests/`, and every other tracked file, including scientific source, frontend fixtures, CI, historical documentation, dependency locks, packaging manifests, generated viewer assets, desktop launchers, example inputs and schemas. These indices contain metadata only. Every path in a TSV is relative to the root of the pinned Git tree.

| File | Use |
|---|---|
| [All tracked files](tracked-files.tsv) | Look up exact repository path, byte size, SHA-256, Git blob ID, mode, task, provenance, sensitivity and revision comparisons. |
| [Coverage by directory](coverage.tsv) | Check file totals by evidence family, subsystem or top-level configuration group. |
| [Tests and fixtures](tests-and-fixtures.tsv) | Find all 109 Python test and support files, frontend test/fixture trees, sample inputs, retained validation fixture directories and designated audit inputs. Each entry links to the full index by the same path and digest. |
| [Ledgers and exceptions](ledgers-and-exceptions.tsv) | Locate historical ledgers, qualification gates and files explicitly named for interruptions, failures, attrition-related issues, retries, skipped tests or recovery. Some reports give these details inside generically named files. The complete index includes those files as well. |

## Evidence entry points

| Audit question | Pinned repository evidence |
|---|---|
| Which source was installed? | The final release source was `2630ec0344580dd02dedcba903bd9a58176804d5`. The recorded wheel SHA-256 is `5e4f6099623cb6f9993f48aeff59e66b3a955edcdf3854e09ff1650b454eed74`. The package ledger also identifies the sdist and viewer manifest. [Distribution receipt](../../validation/remediation/final/package.json) |
| What changed during review? | The audited candidate was `2f567b88628eeb287bacc9febf3b65b3a00bfc7a`. The first corrected wheel used `81c21c8b7dc536a6e2d1a22d446008407f625415`. The qualification ledger links both audit families, retained exceptions and the final findings. [Counterexample dispositions](../../validation/remediation/README.md) · [Chronological ledger](../../validation/remediation/LEDGER.md) |
| Which runs back the comparison? | The final qualification and parity inventories identify run populations, native metrics and direct comparisons. The six family directories cover routing, products, sites, nuclease, biological roles and presentation. [Qualification](../../validation/remediation/final/qualification.json) · [Native parity inventory](../../validation/remediation/final/native-parity.json) · [Integer comparison table](../../validation/remediation/final/integer-parity.tsv) |
| How was historical behavior checked? | The baseline is `25ce3a990ccef9e2daa8937f0c09023498ef4cb5`. Earlier milestone and v1.0.1 audit results remain separately indexed. [Historical workspace results](../../validation/remediation/final/independent/historical-workspaces.json) · [v1.0.1 identity results](../../validation/remediation/final/independent/frozen-v101.json) |
| Where are coverage limits and failed attempts? | The release ledger records interruptions, reruns and outstanding experimental metadata. The final skipped-tests file identifies individual skips. The controlled archive for the four-sample SCI-04 case includes a reproducible fixture. [Final skipped tests](../../validation/remediation/final/skipped-tests.json) · [SCI-04 final run](../../validation/remediation/roles/2630ec0/README.md) |

## Reading a file entry

`sha256` hashes raw bytes as committed, including original compressed bytes for archives. `git_blob_oid` identifies the corresponding Git object. `last_first_parent_change` is the most recent change at this path along the evidence branch's first-parent history. A merge can introduce a file on that history. The three `at_*_source` fields compare the exact mode and blob ID at the same path against the final tested source, audited candidate and v1.0.1 baseline. They take the values `same`, `different` or `absent`. `full_commit_references` lists literal 40-character ancestral commit IDs found in selected text formats. Each reference can describe an earlier run, a comparison or a build. Qualification status comes from the corresponding signed run and package record.

`origin` describes the file's role in this repository. `input` covers reference inputs, fixture data and supplied run designs. `source` covers implementation, reproduction scripts, specifications and test harnesses. `derived` covers generated artifacts, native quantification tables, projections, ledgers and receipts. `mixed` covers evidence archives that can bundle several roles. A retained tool-produced file is an original native execution artifact and is classified as data derived from its analysis inputs. The file label “preserved synthetic audit input” refers specifically to the checked-in disjoint-window case. Other experimental originals and external audit attachments require separate inventories.

`sensitivity` is a conservative handling cue based on file type and path. Scientific fixtures, native artifacts, reports and operational records can include sequence, identifiers, local paths or run details. A “published implementation” label identifies packaged source or configuration already present at this Git revision. It confers no rights to redistribute attached or local materials. These labels support triage and have not undergone a file-by-file confidentiality review.

From a checkout containing the evidence commit, verify a selected file without rendering its content.

```sh
git cat-file blob 8e9bf2e7e10752318f84dc8e64530b704ebe665b:docs/validation/remediation/final/package.json | sha256sum
git rev-parse '8e9bf2e7e10752318f84dc8e64530b704ebe665b^{tree}'
```
