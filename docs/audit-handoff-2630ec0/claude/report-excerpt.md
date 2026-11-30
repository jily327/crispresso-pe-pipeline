# Claude audit report excerpt

The verdict table below reproduces lines 19–27 from the archived transcript. Claude audited revision `2f567b8`. The cover note dates the transcription to 25 November 2026. The full transcript is in the private evidence archive.

| Area | Verdict |
|---|---|
| Development integrity | PASS WITH LIMITATIONS |
| Numerical correctness | **FAIL** (copy-level metrics, F-01) |
| Data-processing correctness | **FAIL** (routing, F-01); demux, trimming and orientation pass |
| Multiple-reference reconciliation | PASS WITH LIMITATIONS (the logic matches my oracle; the backend was not re-run) |
| Statistical correctness | PASS |
| Regression preservation | PASS WITH LIMITATIONS |
| Software release qualification | NOT VERIFIED (no CI; Windows/WSL not run; the developer's wheel bytes are unavailable) |

SHA-256 of the full transcript is `1b123a4b8d0af687dc5b62f6a40f09dbb4d0058f67c0fe9a980104e2ccdde962`. The packaging addendum is reproduced in full alongside the original probes. [Packaging addendum](originals/00_REPORT/PACKAGING_ADDENDUM.md)
