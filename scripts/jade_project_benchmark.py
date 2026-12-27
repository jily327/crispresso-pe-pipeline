"""Run one controlled workflow with the repository's existing offline backend."""

import argparse
import hashlib
import json
import os
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from m7_fixtures import fixture
from test_m7 import case

from peanalyzer import __version__, workflow
from peanalyzer.gui.app import create_app


def test_measure(case, tmp_path):
    options, _ = case
    opts = fixture(options["samples"].parent, samples=4, reads=150)
    opts["crispresso"] = options["crispresso"]
    root = tmp_path / "result"
    app = create_app(upload_root=tmp_path / "private")
    store = app.state.store
    stats = dict(version=__version__)
    t = time.monotonic()
    cpu = time.process_time()
    workflow.execute_workflow(**dict(opts, output=root), policy={}, workers=1)
    stats.update(wall=time.monotonic() - t, cpu=time.process_time() - cpu)
    perf = json.loads((root / "performance.json").read_text())
    stats.update(
        workers=perf["effective_workers"],
        peak=perf["peak_concurrent_jobs"],
        cache=perf["routing_alignment_cache"],
        checks=perf["record_verification"],
    )
    view = store.register_completed("Offline", root, finalize=True, after_run=True)
    stats.update(including_excel=time.monotonic() - t, total_cpu=time.process_time() - cpu)
    if __version__ == "1.3.0":
        from peanalyzer.gui.project_reports import metadata

        meta = metadata(store.opened[view.workspace_id])
        assert meta["version"] == __version__
        with app.state.projects.data(True) as state:
            state["runs"][view.snapshot_id] = dict(**meta, project="Offline", notes="")
        assert not app.state.projects.status()["queue"]
    stats["with_index"] = time.monotonic() - t
    stats["index_seconds"] = stats["with_index"] - stats["including_excel"]
    stats["maxrss"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rows = [
        [
            v.sample_id,
            v.target,
            v.population_scope,
            v.copy_name,
            v.metric_name,
            v.status,
            v.reasons,
            v.numerator,
            v.denominator,
            v.fraction,
        ]
        for v in view.observations
    ]
    stats["rows"] = len(rows)
    stats["identity"] = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    stats["ledgers"] = [
        hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("routing_ledger.jsonl"))
    ]
    assert len(stats["ledgers"]) == 4 and rows
    stats["inputs"] = [
        hashlib.sha256(Path(opts[k]).read_bytes()).hexdigest()
        for k in ("r1", "r2", "samples", "targets", "config")
    ]
    assert stats["workers"] == 1
    Path(os.environ["TIMING_OUTPUT"]).write_text(json.dumps(stats, indent=2))


def summarize(directory):
    versions = {}
    first = None
    for label, version in [("old", "1.2.1"), ("new", "1.3.0")]:
        rows = [json.loads((directory / f"{label}{n}.json").read_text()) for n in range(1, 5)]
        for row in rows:
            if row["version"] != version:
                raise ValueError("Unexpected installed version")
            first = first or row
            for key in ("inputs", "identity", "ledgers", "rows", "workers", "peak"):
                if row[key] != first[key]:
                    raise ValueError("Comparison differs: " + key)
        versions[version] = {
            name: statistics.median(row[name] for row in rows)
            for name in (
                "wall",
                "cpu",
                "including_excel",
                "total_cpu",
                "with_index",
                "index_seconds",
                "maxrss",
            )
        }
    delta = {
        k: 100 * (versions["1.3.0"][k] / versions["1.2.1"][k] - 1)
        for k in ("wall", "cpu", "including_excel", "total_cpu", "with_index")
    }
    return dict(
        scope="Synthetic offline workflow, four samples, 150 pairs per sample per reference, two references, one requested worker. "
        "Includes completion, workbook and new project index. Excludes uploads and queue preparation.",
        versions=versions,
        percent_change=delta,
        observations=first["rows"],
        ledgers=len(first["ledgers"]),
        result_identity=first["identity"],
        pass_10_percent=all(delta[k] <= 10 for k in ("wall", "with_index")),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline_python", type=Path)
    parser.add_argument("candidate_python", type=Path)
    parser.add_argument("output_parent", type=Path)
    args = parser.parse_args()
    directory = Path(tempfile.mkdtemp(prefix="jade-timing-", dir=args.output_parent.absolute()))
    print(directory, flush=True)
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    for label in ("old1", "new1", "new2", "old2", "old3", "new3", "new4", "old4"):
        python = args.baseline_python if label.startswith("old") else args.candidate_python
        env["TIMING_OUTPUT"] = str(directory / (label + ".json"))
        subprocess.run(
            [
                str(python.absolute()),
                "-m",
                "pytest",
                "-q",
                str(Path(__file__).resolve()),
                "--basetemp",
                str(directory / label),
                "--tb=short",
            ],
            env=env,
            check=True,
        )
    summary = summarize(directory)
    data = json.dumps(summary, indent=2)
    (directory / "summary.json").write_text(data + "\n")
    print(data)
    if not summary["pass_10_percent"]:
        raise SystemExit("Review elapsed-time regression above 10%")


if __name__ == "__main__":
    main()
