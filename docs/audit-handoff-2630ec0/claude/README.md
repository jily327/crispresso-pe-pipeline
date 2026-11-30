# Claude audit evidence

The audit examined revision `2f567b8`. The source package identifies the final report as a transcript of the auditor’s November 25, 2026 chat response, made during packaging. The full transcript includes per-sample observations from the experimental dataset and a session path. The restricted archive holds the transcript and the unabridged inventory. The verdict table is available in the [report excerpt](report-excerpt.md).

The 14 files under `originals/` are byte-identical archive members. They include the complete packaging addendum, nine script files, two prepared FASTQ mates and two reference FASTAs. The addendum identifies a superseded nuclease script, a misleading orientation label and corrected scan tallies. [Packaging addendum](originals/00_REPORT/PACKAGING_ADDENDUM.md)

Each prepared mate contains 100 synthetic reads of 123 bases. Independent reconstruction from seed 7 matched every identifier, sequence and quality string in both files. The two FASTAs matched all named synthetic references reconstructed from seeds 99 and 4242. The restricted archive also holds the raw fixtures and end-to-end probe, which include protocol reagents.

## Archive verification

| Check | Result |
|---|---|
| Uploaded ZIP SHA-256 | `1ee54a6818c7170665ca55452b1116f7946b457527a101cc0ec8ac8430a49ae1` |
| Outer ZIP | 215 regular files and 71 directory entries |
| Packaged SHA-256 manifest | All 214 listed file hashes verified. The manifest omits itself. |
| Pre-packaging SHA-256 snapshot | 143 digests match archived file bytes. The 144th records an empty transient file whose absence the archive README documents. |
| Nested wheel | All 116 data hashes and byte counts in RECORD verified. RECORD also lists itself with empty hash and size fields. |
| Nested gzip files | 90 streams decompressed with successful trailer verification. |

The member index covers the ZIP itself, all entries, the wheel contents and all decompressed gzip streams. It gives a public path for every byte match against either the selected originals or frozen revision `2630ec0344580dd02dedcba903bd9a58176804d5`. The restricted inventory maps each ID to its full original member name and container location. Directory entries have no content hash. [Member index](member-index.tsv)
