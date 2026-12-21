# JADE v1.2.0 baseline inspection

Remote main and local HEAD 8f1b9c299fd615e1492be770e348d14fd9bf7b67, distribution 1.1.1.

|Scope|Classification|Source and decision|
|---|---|---|
|Pair identity, barcode assignment and extraction|Existing|fastq, barcodes, demux and analysis_fastq reconcile and prepare pairs. Keep mandatory.|
|Reference orientation, windows, validation|Existing|pe_reference, backend/pe_window, geometry, nuclease/targets. Preserve supplied orientation and existing aligner.|
|Comparator, copy and indel runs|Existing|backend/comparator, routing, metrics/production and nuclease. Keep original execution records and allele reconciliation.|
|Native first, supplementary exact, control exclusion and statistics|Existing|metrics/production.metric uses exact_pe / (exact_wt + exact_pe). Preserve aggregation and statistics definitions.|
|Execution and resources|New|workflow serial metrics loop and repeated geometry in collect_metrics. Isolate sample work, serialize authenticated publication and bound immutable reuse.|
|Cancellation and recovery|Extension|gui/supervision process group, docker_runtime guard and workflow_publication receipts remain authoritative.|
|Profiles and QC|Conflict|Old standard omits exact and routing. Separate policy from profile, keep explicit legacy options. Warnings never authorize a blocked aggregate.|
|Native access, ALSP / ALSW / EPSPS|Extension|backend/native_runs and measurement_exports retain per-run evidence. Show individual denominators separately.|
|Excel, provenance and QC|Extension|gui/summary_tables and summary_workbook already distinguish zero and missing, verify values and protect edits. Extend with versioned projection and CLI export.|
|Optional correction and reference variation|New|Separate descriptive outputs, preserve all original observations and statistics.|
|Viewer and branding|Extension|React wizard, FastAPI worker, verified workspace projection. Retain historical schemas and command names.|
|Distribution and qualification|Extension|Pinned Docker Core 2.3.4, locked dependencies, viewer_build and packaging checks.|
