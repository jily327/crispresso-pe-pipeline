# Candidate distribution publication review

**Only the exact wheel identified below is eligible for the public handoff.** The original source distribution and native replay archive are retained privately. The tested source is `2630ec0344580dd02dedcba903bd9a58176804d5`.

| Original asset | Bytes | Recomputed SHA-256 | Decision |
| --- | ---: | --- | --- |
| `crispresso_pe_pipeline-1.1.0-py3-none-any.whl` | 421,074 | `5e4f6099623cb6f9993f48aeff59e66b3a955edcdf3854e09ff1650b454eed74` | Eligible for public copy |
| `crispresso_pe_pipeline-1.1.0.tar.gz` | 3,492,869 | `48258df0ff64db603e958320df35849e356c07d8b33888999ff7ad365a80ceb1` | Private only |
| `final-native-replays.zip` | 373,126,380 | `50973d5b947557f2f73cf6d6027c901af823ec025fd66145739463822970e08b` | Private only |

All three digests match the retained original release checksums. The wheel and source distribution also match their independently retained build copies and the recorded candidate package hashes. The inspection read the original bytes and expanded nested ZIP, gzip and tar members in memory.

**Wheel.** The inventory covers all 127 members. The 122 package files match the tested revision byte for byte, and the wheel’s `RECORD` verifies the member inventory, sizes and digests. Manual review traced the packaged barcode catalogue, protocol bridge literals and deterministic synthetic fixture literals to identical files in v1.0.1. The scan found no FASTQ/FASTA dataset, instrument read identifiers, matches to the deposited references, secret-bearing filename, recognized credential signature, or private directory. These checks support publication of these exact wheel bytes.

**Source distribution.** Review covered 1,802 top-level files and opened 14 nested allele-table ZIPs. The distribution contains aligned nucleotide strings, native analysis records, historical experimental sample metadata and run-local paths. Public redistribution authority for the historical material could not be established. Keep the complete original privately and list its hash publicly.

**Replay archive.** Review covered 7,508 top-level members and opened 420 nested archives. The contents include prepared and merged FASTQ records, instrument identifiers and full deposited reference sequences. Preserve this archive for authorized private transfer. The public handoff can identify it by size and hash.

A follow-up check located all 32 credential-pattern matches across 12 replay payloads in FASTQ quality lines. Every line matched the corresponding read length and valid Phred range. The private inventory includes the verification receipt.
