# Round 2 CRISPResso2-First Scientific Remediation & Qualification

- **Tested Production Revision**: `1b8f50d3fc535d60ec9bf15d4b3256c3d1afa952` (`package_code_sha256: 2ef27a7b1ed89609257ebdf9843ad0b0f9c75495a4e9794f0f48611cacdfc9ff`)
- **Base Audited Publication HEAD**: `8e9bf2e7e10752318f84dc8e64530b704ebe665b` (production source identical to `2630ec0344580dd02dedcba903bd9a58176804d5`)
- **Historical Baseline (`main`)**: `25ce3a990ccef9e2daa8937f0c09023498ef4cb5`
- **Pinned Native Backend**: `pinellolab/crispresso2@sha256:b7e7971a87769aa584d31d21e199a9abca5f641c4f889c2e807cb6324fc8ce0c` (`CRISPResso 2.3.4`)

## Artifacts in This Directory

- [`package.json`](package.json): Exact SHA-256 digests of the frozen wheel (`crispresso_pe_pipeline-1.1.0-py3-none-any.whl`), sdist (`crispresso_pe_pipeline-1.1.0.tar.gz`), `package_code_sha256`, and `build-identity.json` (`122/122` non-`.dist-info` wheel entries byte-identical to source and clean install).
- [`qualification.json`](qualification.json): Consolidated results across default Python tests (`2,130 passed, 127 skipped, 0 failed`), opt-in genuine `CRISPResso 2.3.4` workflow/retention/recovery suites, frontend Vitest (`66/66`), TypeScript (`tsc --noEmit`), and Chromium E2E suites (`37/37 PASS`).
- [`native-parity.json`](native-parity.json), [`integer-parity.tsv`](integer-parity.tsv), [`direct-parity.xlsx`](direct-parity.xlsx), [`direct-parity.html`](direct-parity.html): `20` fresh standalone `CRISPResso 2.3.4` replay comparisons across `6` genuine managed workflows (`1,240` matched integer fields, `52` matched allele identities, `0` differences, 1-to-1 receipt completeness enforced).
- [`browser-summary.json`](browser-summary.json): Chromium E2E qualification summary across `viewer` (`20/20`), `run` (`6/6`), `recovery` (`8/8`), and `practical` (`3/3`).
- [`historical-readonly.json`](historical-readonly.json): Read-only verification across `v1.0.1` (`25ce3a9`) and `v1.1.0-rc1` (`8e9bf2e`) archives (`0` byte changes, `PRE_POLICY_ARCHIVE` detection verified).

## Unverified / Pending External Scope

- Raw experimental FASTQ files (`EPSPS_1106_R1/R2.fastq.gz`, `ALSW_dif_knots_R1/R2.fastq.gz`) were unavailable in the qualification VM and remain `PENDING` (`NOT VERIFIED`).
- Experimental laboratory data for `ALSP P193S` and `NbPDS Pool1/Pool2`, as well as local Windows/WSL/Docker Desktop deployment, remain `PENDING`.
