"""On-demand, read-only projections. Project metadata never authorizes a result."""

import csv
import io
import json
import threading
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill

from peanalyzer.gui.artifacts import read_bound
from peanalyzer.gui.jade_tables import count_cell
from peanalyzer.workflow_storage import digest, owned

PLOT_LOCK = threading.Lock()


def source_info(view):
    fields = {f.name: f.value for f in view.provenance}
    return dict(
        version=json.loads(fields["source_software"])["pipeline_version"],
        inputs=digest(json.loads(fields["input_identities"])),
        failures=json.loads(fields.get("partial_backend_failures", "null") or "null"),
        references=json.loads(fields.get("individual_references", "[]") or "[]"),
    )


def timing(item):
    result = {}
    for name, fields in [
        (
            "performance.json",
            (
                "requested_workers",
                "effective_workers",
                "peak_concurrent_jobs",
                "worker_limit",
                "limits",
                "wall_seconds",
                "final_verification_seconds",
                "backend_cumulative_seconds",
                "docker_create_seconds",
                "cumulative_stage_seconds",
            ),
        ),
        ("jade-reporting.json", ("excel_seconds",)),
    ]:
        path = owned(item.root, name)
        if not path.is_file() or path.stat().st_size > 8 * 1024**2:
            continue
        try:
            data = json.loads(path.read_bytes())
            for key in fields:
                v = data.get(key)
                if type(v) in (int, float, str, list, dict) and len(str(v)) < 1500:
                    result[key] = v
        except (ValueError, AttributeError, OSError):
            continue
    return result


def target_digest(item):
    # Names alone cannot establish equality of target definitions.
    plan = json.loads(read_bound(item.root, item.records["workflow/plan.json"]))
    return digest(plan["targets"])


def metadata(item):
    v = item.view
    info = source_info(v)
    return dict(
        label=v.label,
        mode=v.mode,
        targets=v.targets,
        target_digest=target_digest(item),
        version=info["version"],
        inputs=info["inputs"],
        warnings=bool(
            info["failures"] or any(o.reasons or o.status != "REPORTABLE" for o in v.observations)
        ),
        samples=sorted(
            set(
                " · ".join(
                    (
                        o.sample_id,
                        o.sample_name,
                        o.editor,
                        o.treatment,
                        o.dpi,
                        o.biological_replicate,
                        o.status,
                    )
                )
                for o in v.observations
            )
        ),
    )


def storage(items):
    files = defaultdict(dict)
    breakdown = []
    for item in items:
        sizes = dict(inputs=0, workspace=0)
        breakdown.append(dict(label=item.view.label, sizes=sizes))
        for name, checksum in item.identity.items():
            if checksum == "directory" or name.startswith("external:"):
                continue
            path = Path(name[6:]) if name.startswith("input:") else owned(item.root, name)
            sizes["inputs" if name.startswith("input:") else "workspace"] += path.stat().st_size
            files[checksum].setdefault(path, set()).add(item.view.label)
    rows = []
    for checksum, paths in files.items():
        if len(paths) > 1 and next(iter(paths)).stat().st_size:
            rows.append(
                dict(
                    sha256=checksum,
                    copies=len(paths),
                    size=next(iter(paths)).stat().st_size,
                    files=[f"{p.name} · {', '.join(sorted(labels))}" for p, labels in paths.items()],
                )
            )
    return dict(
        bytes=sum(p.stat().st_size for paths in files.values() for p in paths),
        breakdown=breakdown,
        duplicates=sorted(rows, key=lambda r: -r["size"])[:100],
    )


def archive(item):
    # This is a workspace copy; external originals remain required.
    stream = io.BytesIO()
    total = 0
    with ZipFile(stream, "w") as z:
        for name, checksum in item.identity.items():
            if name.startswith(("external:", "input:")) or checksum == "directory":
                continue
            path = owned(item.root, name)
            total_limit = 128 * 1024**2 - total
            total += path.stat().st_size
            if total > 128 * 1024**2:
                raise ValueError("Use a filesystem backup for workspaces above 128 MiB.")
            from hashlib import sha256

            with path.open("rb") as handle:
                data = handle.read(total_limit + 1)
            if len(data) > total_limit or sha256(data).hexdigest() != checksum:
                raise ValueError("A workspace file changed during backup.")
            z.writestr(name, data)
    return stream.getvalue()


def definition(row):
    return digest(
        [
            row.target,
            row.copy_name,
            row.metric_name,
            row.population_scope,
            row.policy_id,
            [p.model_dump() for p in row.policy],
            row.routing_conditioned,
            row.definition,
            row.numerator_label,
            row.denominator_label,
        ]
    )


def observations(item):
    for row in item.view.observations:
        yield dict(
            sample=row.sample_id,
            name=row.sample_name,
            series=row.series_id,
            metric=row.metric_name,
            target=row.target,
            copy=row.copy_name,
            population=row.population_scope,
            policy=row.policy_id,
            definition=definition(row),
            status=row.status,
            numerator=row.numerator,
            denominator=row.denominator,
            percentage=row.fraction * 100
            if row.status == "REPORTABLE" and row.fraction is not None
            else None,
            reasons=", ".join(row.reasons),
        )


def compare(items):
    if len(items) != 2:
        raise ValueError("Choose two different verified snapshots.")
    targets = {item.view.snapshot_id: target_digest(item) for item in items}
    tables = []
    for item in items:
        table = {}
        for row in observations(item):
            key = (targets[item.view.snapshot_id], row["sample"], row["definition"], row["series"])
            if key in table:
                raise ValueError("Ambiguous comparison key.")
            table[key] = row
        tables.append(table)
    a, b = tables

    def reference_map(item):
        return {
            (targets[item.view.snapshot_id], r["sample"], r["target"], r["run"]): r
            for r in source_info(item.view)["references"]
        }

    left, right = map(reference_map, items)
    return dict(
        runs=[
            dict(
                **metadata(item),
                timing=timing(item),
                profile=item.view.analysis_profile,
                settings=next((f.value for f in item.view.provenance if f.name == "jade"), None),
            )
            for item in items
        ],
        references=[
            dict(before=left.get(k), after=right.get(k))
            for k in dict.fromkeys([*left, *right])
            if left.get(k) != right.get(k)
        ],
        differences=[
            dict(before=a.get(k), after=b.get(k)) for k in dict.fromkeys([*a, *b]) if a.get(k) != b.get(k)
        ],
        matched=sum(a[k] == b.get(k) for k in a),
    )


def workbook(items, runs):
    book = Workbook(write_only=True)

    def append(sheet, values, header=False):
        cells = []
        for v in values:
            cell = WriteOnlyCell(sheet, value=v)
            if isinstance(v, str):
                if len(v) > 32767:
                    raise ValueError("A value exceeds Excel cell limits.")
                cell.data_type = "s"
            if header:
                cell.font = Font(color="FFFFFF", bold=True)
                cell.fill = PatternFill("solid", fgColor="125D51")
            cells.append(cell)
        sheet.append(cells)

    def sheet(title, headers):
        from openpyxl.utils import get_column_letter

        tab = book.create_sheet(title)
        tab.freeze_panes = "C2"
        for n, h in enumerate(headers, 1):
            tab.column_dimensions[get_column_letter(n)].width = max(19, len(h) + 4)
        append(tab, headers, True)
        return tab

    base = ["Project", "Date", "Workspace", "Snapshot"]
    dashboard = sheet(
        "Dashboard", base + ["Mode", "Version", "Input identity", "Reference snapshot", "Notes"]
    )
    headers = base + [
        "Sample",
        "Name",
        "Series",
        "Metric",
        "Target",
        "Copy",
        "Population",
        "Policy",
        "Definition ID",
        "Status",
        "Numerator",
        "Denominator",
        "Percent",
        "Reasons",
        "Role",
        "Biologically eligible",
    ]
    tables = {
        k: sheet(k, headers)
        for k in ("All Results", "Prime Editing", "Nuclease", "Copy diagnostics", "QC Warnings")
    }
    reference = sheet(
        "Reference Results",
        base
        + [
            "Sample",
            "Target",
            "Native run",
            "Status",
            "Numerator",
            "Denominator",
            "Percentage",
            "Execution",
            "QC",
        ],
    )
    samples = sheet(
        "Sample Metadata",
        base + ["Sample", "Name", "Role", "Editor", "Treatment", "DPI", "Biological replicate"],
    )
    failures = sheet("Failed Executions", base + ["Sample", "Target", "Run", "Reference", "Reasons"])
    history = sheet("Analysis History", base + ["Version", "Profile", "Timing (diagnostic only)"])
    definitions = sheet(
        "Definitions",
        ["Definition ID", "Metric", "Description", "Numerator", "Denominator", "Population", "Policy"],
    )
    seen = set()
    for item in items:
        v = item.view
        meta = runs[v.snapshot_id]
        info = source_info(v)
        prefix = [meta["project"], meta["date"], v.label, v.snapshot_id]
        append(
            dashboard,
            prefix + [v.mode, info["version"], info["inputs"], target_digest(item), meta["notes"]],
        )
        append(history, prefix + [info["version"], v.analysis_profile, json.dumps(timing(item))])
        for r in info["references"]:
            append(
                reference,
                prefix
                + [
                    r["sample"],
                    r["target"],
                    r["run"],
                    r["status"],
                    count_cell(r["numerator"]),
                    count_cell(r["denominator"]),
                    r["percentage"] if r["status"] in ("PASS", "WARNING") else None,
                    r["execution"],
                    r["qc"],
                ],
            )
        for failure in (info["failures"] or {}).get("failures", []):
            append(
                failures,
                prefix
                + [
                    failure["sample_id"],
                    failure["target"],
                    failure["run_id"],
                    failure["reference"],
                    ", ".join(failure["reason_codes"]),
                ],
            )
        ids = set()
        for row, o in zip(observations(item), v.observations):
            row["numerator"] = count_cell(row["numerator"])
            row["denominator"] = count_cell(row["denominator"])
            # Historical archives can expose a default role without recorded eligibility.
            role, eligibility = "Not recorded", "Not recorded"
            if o.biological_eligible is not None:
                role = o.sample_role or "Not recorded"
                eligibility = "Yes" if o.biological_eligible else "No · QC only"
            values = prefix + list(row.values()) + [role, eligibility]
            append(tables["All Results"], values)
            append(tables["Prime Editing" if v.mode == "precise_edit" else "Nuclease"], values)
            if o.copy_name:
                append(tables["Copy diagnostics"], values)
            if o.status != "REPORTABLE" or o.reasons:
                append(tables["QC Warnings"], values)
            if o.sample_id not in ids:
                append(
                    samples,
                    prefix
                    + [
                        o.sample_id,
                        o.sample_name,
                        o.sample_role,
                        o.editor,
                        o.treatment,
                        o.dpi,
                        o.biological_replicate,
                    ],
                )
                ids.add(o.sample_id)
            if row["definition"] not in seen:
                append(
                    definitions,
                    [
                        row["definition"],
                        o.metric_name,
                        o.definition,
                        o.numerator_label,
                        o.denominator_label,
                        o.population_scope,
                        o.policy_id,
                    ],
                )
                seen.add(row["definition"])
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def figure(item, request):
    rows = [
        o
        for o in item.view.observations
        if o.series_id == request.series
        and o.status == "REPORTABLE"
        and o.fraction is not None
        and o.biological_eligible is True
    ]
    if not rows or len({definition(o) for o in rows}) != 1:
        raise ValueError("Choose one series with reportable, biologically eligible observations.")
    stream = io.BytesIO()
    if request.format == "tsv":
        text = io.StringIO()
        writer = csv.writer(text, delimiter="\t")
        writer.writerow(
            [
                "Sample",
                "Editor",
                "Treatment",
                "DPI",
                "Replicate",
                "Target",
                "Series",
                "Percent",
                "Numerator",
                "Denominator",
                "Metric",
                "Denominator definition",
                "Snapshot",
            ]
        )
        for o in rows:
            fields = [
                o.sample_id,
                o.editor,
                o.treatment,
                o.dpi,
                o.biological_replicate,
                o.target,
                o.series_id,
                o.fraction * 100,
                o.numerator,
                o.denominator,
                o.metric_name,
                o.denominator_label,
                item.view.snapshot_id,
            ]
            writer.writerow(
                [
                    "'" + x if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@")) else x
                    for x in fields
                ]
            )
        return text.getvalue().encode("utf-8-sig")
    with PLOT_LOCK:
        import textwrap

        from matplotlib.figure import Figure

        groups = defaultdict(list)
        for o in rows:
            groups[(o.editor, o.treatment, o.dpi)].append(o.fraction * 100)
        keys = sorted(groups, reverse=request.reverse)
        if len(keys) > 40:
            raise ValueError("Use the table export for more than 40 groups.")
        fig = Figure(figsize=(min(20, max(7, len(keys) * 1.15)), 6), layout="constrained")
        ax = fig.subplots()
        ax.set_title(rows[0].metric_name, parse_math=False)
        ax.set_ylabel("Percent")
        for i, key in enumerate(keys):
            values = groups[key]
            if request.style == "box":
                ax.boxplot([values], positions=[i], showfliers=False, manage_ticks=False)
            elif request.style == "bar":
                ax.bar(i, sum(values) / len(values), color=request.color, alpha=0.24)
            ax.scatter(
                [i + 0.42 * ((j + 0.5) / len(values) - 0.5) for j in range(len(values))],
                values,
                color=request.color,
            )
        ax.set_xticks(
            range(len(keys)),
            [textwrap.fill(" / ".join(k), 40) for k in keys],
            rotation=40,
            ha="right",
            parse_math=False,
        )
        ax.set_ylim(bottom=0)
        ax.spines[["top", "right"]].set_visible(False)
        note = f"{rows[0].target} · {rows[0].denominator_label} · {request.style} · eligible observations only"
        if request.style == "bar":
            note += " · unweighted arithmetic mean"
        ax.set_xlabel(
            textwrap.fill(note, 90) + "\n" + item.view.snapshot_id, fontsize=8, parse_math=False
        )
        fig.savefig(stream, format=request.format, dpi=300)
    return stream.getvalue()
