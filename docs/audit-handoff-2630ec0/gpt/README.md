# Original GPT scientific audit

The original report assessed the audited revision `2f567b88628eeb287bacc9febf3b65b3a00bfc7a`. The later remediation and its validation have separate records. [Original HTML report](scientific-audit.html) · [Remediation ledger](../../validation/remediation/LEDGER.md)

| Original item | Identity |
| --- | --- |
| Uploaded ZIP | `PEAnalyzer-scientific-audit-evidence-b31df0a69ce7421e94625d55b529af19.zip` |
| ZIP SHA-256 | `b7680f44bae578d6793e98a5f35bf992e9a45e0d7f307ebb8ace95a7ed0bd5b4` |
| Original HTML report SHA-256 | `ef4b56226f78d1c2918474c3b60f6152d5d3e20c93aee43cb3226ddd46e73a82` |
| Original checksum manifest SHA-256 | `1791d30674fdc556caabdee60c99ff48240dde83935e0dfbab53030977539e74` |

All 148 original ZIP members passed CRC validation. The original checksum manifest lists 147 members, each verified against its uncompressed member bytes. The 148th member is the manifest itself. The HTML is the original report named in that manifest. The plain-text rendering in the audit workspace is a separate derived file. [Original checksum manifest](SHA256SUMS) · [Original reproduction notes](REPRODUCE.txt)

The public index locates 128 reviewed original members. It lists 84 newly stored unique originals, 42 exact matches in repository commit `8e9bf2e7e10752318f84dc8e64530b704ebe665b`, and two members which share content with another recovered original. Audit scripts and the report are available beside this file. The ZIP holds 69 additional original member payloads with their original names. In the index, a leading `docs/` denotes a path at that repository revision, `!` denotes a member within a container, and `[gunzip]` denotes the decompressed content of a gzip file. Twenty original members remain in the privately retained archive, including real allele and reference data, experimental pair-by-pair ledgers and host-specific execution details. [Reviewed public member index](public-members.csv) · [Reviewed original payloads](reviewed-original-members.zip)

The four input fixtures have public deterministic generators. The stored mate sequences, identifiers and quality strings were checked against those recipes for 130 control-workflow pairs, 15 dimer pairs, nine disjoint-window pairs and 16 display-gate pairs. The fixture materials include artificial references and artificial sample records. The archive's sensitivity script uses the F1 barcode from the repository's documented public catalog. Handoff verification covered archive integrity and provenance. [Synthetic PE generator](../../../src/peanalyzer/backend/synthetic.py) · [Synthetic nuclease fixture](../../../tests/m8_fixtures.py) · [Two-site test fixture](../../../tests/test_intended_sites_workflow.py) · [Barcode catalog](../../../src/peanalyzer/barcode_sets/qi_hitom_v1.csv)
