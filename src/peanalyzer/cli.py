"""Command-line boundary, kept separate from reusable validation functions."""

import argparse
import json
import logging
import signal
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

from peanalyzer import __version__
from peanalyzer.schemas import MIN_BIOLOGICAL_REPLICATES
from peanalyzer.validation import MetadataError, validate_metadata


@contextmanager
def sigterm_cleanup():
    """CLI cancellation unwinds demux staging; API callers own their signals."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    def terminate(signum, frame):
        raise SystemExit(128 + signum)
    previous = signal.signal(signal.SIGTERM, terminate)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="peanalyzer", description="Prime-editing metadata, demultiplexing and biological-sample statistics")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate metadata without running sequence analysis")
    validate.add_argument("--samples", type=Path, required=True)
    validate.add_argument("--targets", type=Path, required=True)
    validate.add_argument("--config", type=Path, required=True)
    validate.add_argument("--barcodes", type=Path, help="catalog for ID-based full metadata")
    demux = commands.add_parser("demux", help="stream paired FASTQ into expected samples and barcode QC")
    for name in ("r1", "r2", "samples", "config", "output"):
        demux.add_argument(f"--{name}", type=Path, required=True)
    demux.add_argument("--barcodes", type=Path, help="custom CSV catalog; defaults to bundled catalog for qi_hitom_v1")
    haplotypes = commands.add_parser("haplotypes", help="measure two intended substitutions in verified paired reads")
    haplotypes.add_argument("--demux-root", type=Path, required=True)
    haplotypes.add_argument("--references", type=Path, required=True, help="single-panel WT/intended_PE FASTA")
    for mate in ("r1", "r2"):
        haplotypes.add_argument(f"--analysis-{mate}-trim-5p", type=int, required=True)
    haplotypes.add_argument("--copy-marker-start", type=int, action="append", default=[],
                            help="0-based start of a 15 nt copy marker, repeat for disjoint markers")
    haplotypes.add_argument("--negative-control", action="append", default=[], help="declared control barcode ID")
    for name in ("summarize", "stats"):
        command = commands.add_parser(name, help="aggregate biological samples" if name == "summarize" else "test explicit biological contrasts")
        for option in ("manifest", "samples", "output"):
            command.add_argument(f"--{option}", type=Path, required=True)
        if name == "stats":
            command.add_argument("--contrasts", type=Path, required=True)
            command.add_argument("--max-permutations", type=int, default=100_000)
            command.add_argument("--min-biological-replicates", type=int, default=MIN_BIOLOGICAL_REPLICATES,
                                 help="minimum reportable samples per arm or complete paired blocks (default: %(default)s)")
    compare_windows = commands.add_parser("compare-nuclease-windows", help="compare matched primary W2 and exploratory TIGR measurements")
    for role in ("primary", "exploratory"):
        compare_windows.add_argument("--" + role, type=Path, required=True, help="nuclease metric result JSON")
    command = commands.add_parser("report", help="render a completed M5 result as an offline report")
    command.add_argument("--result", type=Path, required=True)
    command.add_argument("--output", type=Path, required=True)
    from peanalyzer.reporting_models import DEFAULT_TITLE, ReportingError
    command.add_argument("--title", default=DEFAULT_TITLE)
    for name in ("run", "analyze"):
        workflow = commands.add_parser(name, help="execute a validated local workflow from raw FASTQ" if name == "run" else "analyze an immutable verified demux archive")
        for option in ("samples", "targets", "config", "output"):
            workflow.add_argument("--" + option, type=Path, required=True)
        if name == "run":
            workflow.add_argument("--r1", type=Path, required=True)
            workflow.add_argument("--r2", type=Path, required=True)
        else:
            workflow.add_argument("--demux-root", type=Path, required=True)
        workflow.add_argument("--crispresso", required=True)
        workflow.add_argument("--runtime-digest", required=True)
        for option in ("barcodes", "contrasts", "tolerance-policies"):
            workflow.add_argument("--" + option, type=Path)
        workflow.add_argument("--title", default=DEFAULT_TITLE)
        workflow.add_argument("--analysis-r1-trim-5p", type=int)
        workflow.add_argument("--analysis-r2-trim-5p", type=int)
        workflow.add_argument("--analysis-profile", choices=["advanced", "standard"],
                              help="standard: CRISPResso2-based native and allele-table analysis (supported precise_edit and single-reference indel_nuclease); "
                                   "advanced (legacy): standard plus raw-pair verification, copy routing and multi-copy reconciliation")
        workflow.add_argument("--qc-mode", choices=["direct","standard","strict"], help="Default: standard")
        workflow.add_argument("--workers", choices=[1,2,4,8], type=int, default=2)
        workflow.add_argument("--cache", action=argparse.BooleanOptionalAction, default=True)
        for flag in ("exact","chromosome","depth-warning","auto-orientation"):
            workflow.add_argument("--"+flag, action=argparse.BooleanOptionalAction)
        workflow.add_argument("--background-control", metavar="BARCODE")
        workflow.add_argument("--resume", action="store_true")
        workflow.add_argument("--force", action="append", default=[], choices=["demux", "analysis", "routing", "metrics", "statistics", "report", "all"])
    export = commands.add_parser('export-excel',help='Verify and export a completed workspace without replacing existing files')
    export.add_argument('--output',type=Path,required=True)
    args = parser.parse_args(argv)
    from peanalyzer.demux import DemuxError, demultiplex
    from peanalyzer.fastq import FastqError
    from peanalyzer.validation import load_config
    from peanalyzer.aggregation import AggregationError, summarize
    from peanalyzer.statistics import stats
    from peanalyzer.workflow_storage import WorkflowError
    try:
        if args.command in ("run", "analyze"):
            from peanalyzer.workflow import execute_workflow
            options = vars(args).copy()
            options["mode"] = options.pop("command")
            options["argv"] = ([str(Path(sys.argv[0]).resolve()), *sys.argv[1:]] if argv is None else [parser.prog, *argv])
            mode = options.pop("qc_mode")
            switches = {k:options.pop(k) for k in ("exact","chromosome","depth_warning","auto_orientation","background_control")}
            choices = {k:v for k,v in switches.items() if v is not None}
            if args.analysis_profile and (mode or choices):
                parser.error("Use either legacy --analysis-profile or JADE QC settings")
            if args.analysis_profile is None:
                options.pop("analysis_profile")
                if args.resume and not mode and not choices:
                    from peanalyzer.workflow_storage import read_json, owned
                    from peanalyzer.policy import Policy
                    old = read_json(owned(args.output,"workflow/plan.json"))["normalized_options"]
                    options["analysis_profile"] = old.get("analysis_profile","advanced")
                    if "jade" in old:
                        options["policy"] = {k:v for k,v in old["jade"].items() if k in Policy.model_fields}
                        if old["analysis_modes"]==["indel_nuclease"]:
                            options["policy"].update(exact=None,chromosome=options["analysis_profile"]=="advanced")
                else:
                    options["policy"] = dict(mode=mode or "standard",**choices)
            with sigterm_cleanup():
                report = execute_workflow(**options)
            if not args.resume or 'policy' in options:
                import time
                from peanalyzer.workflow_storage import atomic_json, owned
                start = time.monotonic()
                try:
                    from peanalyzer.gui.summary_workbook import export_completed
                    reporting = dict(status='PASS',workbook=export_completed(args.output))
                except Exception as exc:
                    reporting = dict(status='FAILED',error=str(exc))
                reporting['excel_seconds'] = time.monotonic()-start
                report['reporting'] = reporting
                if 'policy' in options:
                    atomic_json(owned(args.output,'jade-reporting.json'),reporting)
        elif args.command=='export-excel':
            from peanalyzer.gui.summary_workbook import export_completed
            try:
                report = dict(workbook=export_completed(args.output))
            except Exception as exc:
                parser.error(str(exc))
        elif args.command == "haplotypes":
            from peanalyzer.haplotypes import measure_haplotypes
            try:
                report = measure_haplotypes(args.demux_root, args.references,
                                            (args.analysis_r1_trim_5p, args.analysis_r2_trim_5p),
                                            args.copy_marker_start, args.negative_control)
            except ValueError as exc:
                raise MetadataError(str(exc)) from exc
        elif args.command == "validate":
            report = validate_metadata(args.samples, args.targets, args.config, args.barcodes)
        elif args.command == "compare-nuclease-windows":
            from peanalyzer.nuclease.window_comparison import compare
            try:
                report = compare(args.primary, args.exploratory)
            except ValueError as exc:
                raise MetadataError(str(exc)) from exc
        elif args.command == "report":
            from peanalyzer.reporting import generate_report
            mode = options.pop("qc_mode")
            switches = {k:options.pop(k) for k in ("exact","chromosome","depth_warning","auto_orientation","background_control")}
            choices = {k:v for k,v in switches.items() if v is not None}
            if args.analysis_profile and (mode or choices):
                parser.error("Use either legacy --analysis-profile or JADE QC settings")
            if args.analysis_profile is None:
                options.pop("analysis_profile")
                if args.resume and not mode and not choices:
                    from peanalyzer.workflow_storage import read_json, owned
                    from peanalyzer.policy import Policy
                    old = read_json(owned(args.output,"workflow/plan.json"))["normalized_options"]
                    options["analysis_profile"] = old.get("analysis_profile","advanced")
                    if "jade" in old:
                        options["policy"] = {k:v for k,v in old["jade"].items() if k in Policy.model_fields}
                        if old["analysis_modes"]==["indel_nuclease"]:
                            options["policy"].update(exact=None,chromosome=options["analysis_profile"]=="advanced")
                else:
                    options["policy"] = dict(mode=mode or "standard",**choices)
            with sigterm_cleanup():
                manifest = generate_report(result_path=args.result, output=args.output, title=args.title)
            report = dict(output=str(args.output), report_contract_version=manifest.report_contract_version,
                          source_result_sha256=manifest.source_result_sha256, artifacts=len(manifest.artifacts))
        elif args.command in ("summarize", "stats"):
            options = dict(manifest_path=args.manifest, samples_path=args.samples, output=args.output)
            mode = options.pop("qc_mode")
            switches = {k:options.pop(k) for k in ("exact","chromosome","depth_warning","auto_orientation","background_control")}
            choices = {k:v for k,v in switches.items() if v is not None}
            if args.analysis_profile and (mode or choices):
                parser.error("Use either legacy --analysis-profile or JADE QC settings")
            if args.analysis_profile is None:
                options.pop("analysis_profile")
                if args.resume and not mode and not choices:
                    from peanalyzer.workflow_storage import read_json, owned
                    from peanalyzer.policy import Policy
                    old = read_json(owned(args.output,"workflow/plan.json"))["normalized_options"]
                    options["analysis_profile"] = old.get("analysis_profile","advanced")
                    if "jade" in old:
                        options["policy"] = {k:v for k,v in old["jade"].items() if k in Policy.model_fields}
                        if old["analysis_modes"]==["indel_nuclease"]:
                            options["policy"].update(exact=None,chromosome=options["analysis_profile"]=="advanced")
                else:
                    options["policy"] = dict(mode=mode or "standard",**choices)
            with sigterm_cleanup():
                result = summarize(**options) if args.command == "summarize" else stats(
                    **options, contrasts_path=args.contrasts, max_permutations=args.max_permutations,
                    min_biological_replicates=args.min_biological_replicates)
            report = dict(output=str(args.output), observations=len(result.observations),
                          group_summaries=len(result.group_summaries), contrasts=len(result.contrasts),
                          statistics_contract_version=result.statistics_contract_version)
        else:
            logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
            mode = options.pop("qc_mode")
            switches = {k:options.pop(k) for k in ("exact","chromosome","depth_warning","auto_orientation","background_control")}
            choices = {k:v for k,v in switches.items() if v is not None}
            if args.analysis_profile and (mode or choices):
                parser.error("Use either legacy --analysis-profile or JADE QC settings")
            if args.analysis_profile is None:
                options.pop("analysis_profile")
                if args.resume and not mode and not choices:
                    from peanalyzer.workflow_storage import read_json, owned
                    from peanalyzer.policy import Policy
                    old = read_json(owned(args.output,"workflow/plan.json"))["normalized_options"]
                    options["analysis_profile"] = old.get("analysis_profile","advanced")
                    if "jade" in old:
                        options["policy"] = {k:v for k,v in old["jade"].items() if k in Policy.model_fields}
                        if old["analysis_modes"]==["indel_nuclease"]:
                            options["policy"].update(exact=None,chromosome=options["analysis_profile"]=="advanced")
                else:
                    options["policy"] = dict(mode=mode or "standard",**choices)
            with sigterm_cleanup():
                report = demultiplex(r1=args.r1, r2=args.r2, samples_path=args.samples,
                                     barcodes_path=args.barcodes, config=load_config(args.config), output=args.output,
                                     command_argv=([str(Path(sys.argv[0]).resolve()), *sys.argv[1:]] if argv is None
                                                   else [parser.prog, *argv]))
    except (MetadataError, FastqError, DemuxError, AggregationError, ReportingError, WorkflowError, OSError) as exc:
        label = {"export-excel":"Excel export", "haplotypes": "Haplotype measurement", "validate": "Validation", "demux": "Demultiplexing", "compare-nuclease-windows": "Window comparison", "summarize": "Summarization", "stats": "Statistics", "report": "Reporting", "run": "Workflow", "analyze": "Workflow"}[args.command]
        print(f"{label} failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0
