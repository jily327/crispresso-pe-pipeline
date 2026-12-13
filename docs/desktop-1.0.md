# PEAnalyzer 1.0 desktop use

For the v1.0.1 maintenance upgrade, follow the [guarded Docker installation and rollback instructions](docker-runtime-1.0.1.md); the new launcher rejects the old persistent-container wrapper. Also see [release notes](release-notes-1.0.1.md) and the [Windows smoke-test checklist](validation/v1.0.1-audit-remediation/WINDOWS_SMOKE_TEST.md). Keep the permanent BAT and library roots; install the new wheel into a separate release directory before updating `peanalyzer-current`.

The desktop release adds Light/Dark themes, a bounded analysis library, optional
Windows Explorer reveal, and a top-level results workbook. Scientific
calculations are unchanged. The v1.0.1 recovery and credential improvements retain
the M11B/M11C supervision and deletion-safety guarantees.

## Light and Dark

Use **Theme** in the application header in Setup, Run, Recovery or Results.
First use always selects Light, regardless of the operating system preference.
An explicit choice is stored in this browser's local storage. If browser storage
is disabled the choice lasts for the current page. Generated scientific SVG/HTML
reports retain their stored appearance and bytes.

## Discover previous analyses

Configure one or more explicit directories on the local launcher:

```sh
peanalyzer-viewer --workspace-library-root "$HOME/PEAnalyzer-analyses"
```

Use **Refresh library** in Open Existing Analysis after another run appears.
Discovery never runs a scientific stage or writes into a workspace. It uses at
most four directory levels, 5,000 directories, 20,000 directory entries and 500
workspace candidates per refresh, with 2 MiB marker limits. Narrow your configured
roots if the UI reports a discovery limit. Symlink directories/markers and special
files are excluded. Overlapping roots are deduplicated. The browser supplies no
filesystem paths to discovery or Explorer.

Labels use stored workflow software provenance, not version text in folder names.
**Detected — verification required** is catalogue metadata, not a scientific
verification claim. Open and verify still runs the full existing verifier.
Malformed or unsupported contracts stay visible as incompatible. If full Open
fails, the verifier's error remains visible. Incomplete workspaces keep
**Incomplete — use Recovery**, including after a failed Open. Other incompatibilities
remain labelled incompatible. Duplicate workspace names include a unique parent/path
suffix. Missing completion markers are labelled **Incomplete — use Recovery**;
register these explicitly with `--recover-workspace` to inspect recovery.
Discovery does not automatically authorize recovery or migrate schemas.

Old analyses are opened read-only. No workbook is added merely by viewing a
historical analysis, including through Recovery's Open Results action. Keep source
inputs and their recorded paths available for full verification.

## One permanent Windows launcher

Copy `desktop/PEAnalyzer.bat` to Windows once. It starts Docker Desktop if needed,
waits up to three minutes for Docker in Ubuntu-24.04, and calls the stable WSL entry
`~/peanalyzer-current/run-oneclick.sh`. It contains no release version.

Install each release into its own WSL directory, for example:

```sh
mkdir -p "$HOME/peanalyzer1.0.1"
python3 -m venv "$HOME/peanalyzer1.0.1/venv"
"$HOME/peanalyzer1.0.1/venv/bin/pip" install '/path/to/crispresso_pe_pipeline-1.0.1-py3-none-any.whl[gui]'
cp desktop/run-oneclick.sh "$HOME/peanalyzer1.0.1/run-oneclick.sh"
chmod +x "$HOME/peanalyzer1.0.1/run-oneclick.sh"
ln -sfn "$HOME/peanalyzer1.0.1" "$HOME/peanalyzer-current"
```

Replace `/path/to/` with the downloaded, qualified release wheel location. The
stable entry must be a symlink (not an
existing ordinary directory). Point it at the next installed release to update;
the permanent BAT remains unchanged. Keep the previous release for rollback.

The launcher reads the installed distribution version. New output parents are
`$HOME/PEAnalyzer-analyses/v<installed-version>/`; discovery scans the common parent.
Set `PEANALYZER_LIBRARY_ROOT` in the WSL login environment to choose another stable
library location. Set `PEANALYZER_CRISPRESSO` to the existing qualified executable
wrapper, or install it at the release's `bin/CRISPResso`. The launcher checks Docker
availability. Execution checks CRISPResso2 2.3.4 and the executable bytes; the
qualified image digest is declared, not independently attested by the launcher.
On WSL, the launcher waits for the server-generated local URL and requests
that Windows open it in the default browser via PowerShell. This is best-effort:
if Windows interop or browser launch fails, open the printed URL manually; the
server stays running. The token-bearing URL is recorded in a private (0600),
uniquely named temporary log; do not share it. Startup errors stay visible in
the BAT console. Extra CLI arguments may be passed to `run-oneclick.sh`.

## Completed analysis convenience

A newly completed GUI job attempts Explorer reveal once on the server, after
verified publication and summary finalization. On WSL this uses `wslpath -w` and
`explorer.exe /select,` via argument arrays, without a shell. The request asks Explorer to show the
parent folder with the analysis selected. A launched Explorer request is reported
as requested, not confirmed visible: normal nonzero exit codes and a wait timeout
do not prove desktop failure. Process launch/conversion failures remain warnings. Reloading a page and opening an older
analysis do not trigger automatic reveal. **Open output folder** retries manually
for any currently verified completed workspace. Unsupported desktops or Explorer
errors show a nonfatal message and never change COMPLETED or scientific output.

## PEAnalyzer_Summary.xlsx

New PE and nuclease GUI jobs automatically publish `PEAnalyzer_Summary.xlsx` at
the output root after verification. **Open Summary first.** CLI `run` and
`analyze` do not generate the workbook. The GUI defaults to Standard and the
CLI retains its Advanced default. Reopening a historical workspace does not
regenerate or replace any export. If Excel publication fails, the GUI warns
and the verified results remain available.

Each row identifies the sample, barcode, target, treatment, role and profile.
The accepted GUI sample order is preserved. Without that order, the verified CSV
order is used when available, otherwise barcode order. Counts are literal text
to preserve large integers. A blank primary cell means no reportable value.
Check the stored status, reasons, QC, prepared count and runtime alongside it.
A measured zero remains numeric. Runtime qualification is independent of the
measurement status. Review any **UNQUALIFIED_RUNTIME** before using a result.
Original CRISPResso2 retains native observations even when the target estimate
is withheld. Native aligned depth and the assessable denominator can differ.

- **CRISPResso Prime-edited reference %** uses the stored target reference
  assignment count divided by native aligned reads. Modified % describes
  differences relative to a reference. Assignment alone does not establish
  exact product identity. See Derived allele measurements for allele-based results.
- **Independent Exact PE %** is supplementary. Open Independent measurements
  for exact intended pairs divided by exact WT plus exact intended pairs.
  Compare this denominator with prepared pairs. Eligible / prepared and excluded
  pairs are shown only for a verified common population. A tiny subset cannot
  establish whole-sample frequency. No new eligibility cutoff is applied.
  Standard shows **Not requested** for skipped independent measurements.
- **Indel %** uses stored insertion-or-deletion reads divided by assessable
  aligned reads in the selected window. Substitution alone contributes to
  Modified % but does not count as indel. Insertion-containing and
  deletion-containing percentages overlap. Do not add them. Window coordinates
  are zero-based and inclusive. Only the target or permitted combined observation
  appears in Summary. Copy-conditioned results remain in Nuclease summary.

Rows marked QC only are excluded from biological inference. PCR, no-template,
legacy negative controls and technical replicates retain their observations.
Biological negative controls participate in biological summaries. Role alone
does not split groups. The condition key uses editor, treatment and dpi.
Read-weighted pooled fractions and equal-weight sample means are separate.

Results and completed runs show **Excel summary integrity** separately from
scientific **Verified**. Exactly two top-level regular files are excluded from the
scientific snapshot: `PEAnalyzer_Summary.xlsx` and `~$PEAnalyzer_Summary.xlsx`.
Creating, opening, editing or deleting these files does not hide unchanged science.
Unknown files, nested lookalikes, directories, symlinks and scientific artifacts
retain the original strict integrity checks. Scientific inventories may not claim
these reserved presentation filenames.

A workbook generated in this server session is checked against its captured SHA-256;
changed bytes are labelled changed and missing files are labelled missing. The check
runs on window focus, every ten seconds while visible, or **Check summary integrity**.
After restart, CONTENTS_MATCH checks current table values, identities,
definitions and percentage formats against verified records. Original generated
bytes and historical GUI input order cannot be authenticated. Legacy PE files
retain their six-column counts check and legacy nuclease files keep their
detailed table checks. Files are never silently overwritten.
A newly appearing or invalid workbook is unverified. Opening old analyses never
creates or rewrites an export or integrity receipt.

Back up the entire analysis and source inputs. Backup is not supported workspace
relocation: absolute lineage and recovery authentication bind paths and, for
recovery, host/account/root identity. Never move old analyses merely to place them
under a newer version directory. Configure additional library roots instead.
