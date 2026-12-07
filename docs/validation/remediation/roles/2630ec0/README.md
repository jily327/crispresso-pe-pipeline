# SCI-04 on the final installed wheel

The installed candidate `2630ec0344580dd02dedcba903bd9a58176804d5` completed
the original synthetic four-sample workflow. The wheel SHA-256 was
`5e4f6099623cb6f9993f48aeff59e66b3a955edcdf3854e09ff1650b454eed74`.
The run used fresh output directories for the workflow and each standalone
CRISPResso2 2.3.4 execution.

| Sample | Role | Managed indel/aligned | Direct indel/aligned | Native integers checked | Differences |
|---|---|---:|---:|---:|---:|
| bc001 | Treatment A | 1/10 | 1/10 | 43 | 0 |
| bc002 | PCR negative control | 90/100 | 90/100 | 43 | 0 |
| bc003 | Treatment B | 2/10 | 2/10 | 43 | 0 |
| bc004 | Treatment B | 3/10 | 3/10 | 43 | 0 |

Treatment A had one eligible biological replicate. Its mean and pooled
fraction were both 0.10. Sample SD was unavailable and the requested contrast
had null effect, p and q. The viewer and workbook preserved the populated
PCR control at 90/100 and marked it biologically ineligible. Across all four
standalone runs the prepared mate hashes, image, effective arguments,
reference windows and native allele identities and abundances matched.

The first focused test invocation used a read-only account home. Six workflows
failed when initializing their recovery-key directory. Using the established
writable account home, all 19 role, empty-control, workbook and schema tests
passed with zero skips.

`verified.json` records workflow verification, direct allele recount, GUI and
Excel evidence. `standalone-parity.json` binds the four independent direct
receipts and the archive. `installed-regressions.json` records both test runs.
`native-evidence.zip` preserves the synthetic inputs, exact standalone commands,
complete managed native reports and direct scientific evidence. After
unpacking, use the commands documented in the [SCI-04 ledger](../README.md#standalone-crispresso-replay).
