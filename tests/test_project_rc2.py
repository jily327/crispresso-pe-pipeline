"""Regression tests for the three JADE 1.3.0 RC2 review findings."""

import csv
from dataclasses import replace
from io import BytesIO
import json
import os

from openpyxl import load_workbook
import pytest

from m7_fixtures import fixture, write_csv
from m11b_helpers import application, reviewed
from test_m7 import case
from test_projects import API, MAPPING, contents, workbook
from peanalyzer import workflow
from peanalyzer.gui import project_reports
from peanalyzer.gui.job_models import BackendNotice
from peanalyzer.gui.models import ErrorDetail
from peanalyzer.gui.project_api import Batch, Command
from peanalyzer.gui.project_import import inspect_sheet
from peanalyzer.gui.sample_workbook import COLUMNS
from peanalyzer.gui.workspace import WorkspaceStore

MIXED = dict(MAPPING, target="Locus")
TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def mixed():
    book = workbook()
    sheet = book.active
    sheet["A3"] = "T-01"
    sheet["B3"] = "4B"
    sheet.append(["T-03", "4A", "third", "editor", "condition", 1, "1"])
    for number, label in enumerate(["Locus", "GeneA", "GeneB", "GeneA-homolog"], 1):
        sheet.cell(number, 8, label)
    sheet["I1"] = "Notes"
    sheet["J1"] = "Date"
    return book


def test_target_selection_is_explicit_and_filters_rows_within_one_pool(tmp_path):
    _, client, *_ = application(tmp_path)
    data = contents(mixed())

    def read(target):
        response = client.post(
            API + "sheet",
            content=data,
            headers={"Content-Type": TYPE},
            params={"mapping": json.dumps(MIXED), "target": target},
        )
        assert response.status_code == 200, response.text
        return response.json()

    pending = read("")
    assert pending["targets"] == ["GeneA", "GeneB", "GeneA-homolog"]
    assert pending["unmapped"] == ["Notes", "Date"] and pending["pools"] == []
    for label, number, other, name in [("GeneA", 2, "GeneB", "first"), ("GeneB", 3, "GeneA", "second")]:
        result = read(label)
        assert not result["errors"] and not result["shared_barcodes"]
        (pool,) = result["pools"]
        assert pool["id"] == "T-01" and pool["rows"] == [number]
        (sample,) = pool["samples"]
        assert "target" not in sample and sample["sample_name"] == name
        assert result["excluded"] == [
            {"pool": "T-01", "target": other, "row": 5 - number},
            {"pool": "T-03", "target": "GeneA-homolog", "row": 4},
        ]
    with pytest.raises(ValueError, match="target"):
        inspect_sheet(data, "", MIXED, target="genea")


@pytest.mark.parametrize("invalid", [None, "  ", 42, "=1+1"])
def test_invalid_target_even_in_excluded_pool(invalid):
    book = mixed()
    book.active["H4"] = invalid
    with pytest.raises(ValueError, match="Row 4.*target"):
        inspect_sheet(contents(book), "", MIXED, target="GeneA")


@pytest.mark.parametrize("identity", ["id", "sequences"])
def test_shared_barcode_detection(identity):
    book = mixed()
    sheet = book.active
    mapping = MIXED.copy()
    profile = "qi_hitom_v1"
    if identity == "id":
        sheet["B3"] = "4A"
    else:
        profile = "custom"
        mapping.update(forward_barcode="F", reverse_barcode="R")
        sheet["K1"], sheet["L1"] = "F", "R"
        for i in (2, 3, 4):
            sheet.cell(i, 11, "AAAAAAAA")
            sheet.cell(i, 12, "CCCCCCCC")
    data = contents(book)
    for target in ["GeneA", "GeneB"]:
        result = inspect_sheet(data, "", mapping, profile, target=target)
        assert len(result["pools"]) == 1
        (shared,) = result["shared_barcodes"]
        assert shared["pool"] == "T-01"
        assert shared["rows"] == [2, 3] and shared["targets"] == ["GeneA", "GeneB"]
        assert shared["barcodes"] == (["4A"] if identity == "id" else ["4A", "4B"])


def test_no_target_mapping_and_single_target():
    book = workbook()
    book.active["H1"] = "Locus"
    book.active["H2"] = book.active["H3"] = "GeneA"
    data = contents(book)
    manual = inspect_sheet(data, "", MAPPING)
    assert manual["unmapped"] == ["Locus"] and not manual["targets"]
    assert "target" in manual["fields"] and "target" not in COLUMNS
    single = inspect_sheet(data, "", MIXED)
    assert single["targets"] == ["GeneA"] and single["pools"] == manual["pools"]
    with pytest.raises(ValueError, match="target"):
        inspect_sheet(data, "", MAPPING, target="GeneA")


def test_all_fifteen_fields_save(tmp_path):
    app, client, *_ = application(tmp_path)
    app.state.uploads.root = tmp_path / "private"
    mapping = {k: k for k in ("pool_id", *COLUMNS, "target")}
    assert len(mapping) == 15
    response = client.post(API + "mapping", json=dict(project="Study", mapping=mapping))
    assert response.status_code == 200, response.text
    assert client.get(API + "library").json()["maps"]["Study"] == mapping
    assert (
        client.post(
            API + "mapping", json=dict(project="Study", mapping=dict(mapping, extra="extra"))
        ).status_code
        == 422
    )


def test_workbook_roles_and_legacy_comparison(case, tmp_path):
    options = fixture(tmp_path / "role_inputs", samples=4, reads=2)
    options["crispresso"] = case[0]["crispresso"]
    with options["samples"].open() as handle:
        samples = list(csv.DictReader(handle))
    for sample, role in zip(
        samples, ["experimental", "technical_replicate", "experimental", "pcr_negative_control"]
    ):
        sample["sample_role"] = role
    write_csv(options["samples"], list(samples[0]), samples)
    workflow.execute_workflow(**options)
    store = WorkspaceStore([])
    view = store.register_completed("Controls", options["output"])
    item = store.opened[view.workspace_id]
    runs = {view.snapshot_id: dict(project="QC", date="2026-12-27", notes="Synthetic")}
    data = project_reports.workbook([item], runs)
    book = load_workbook(BytesIO(data))
    for name in ("All Results", "Prime Editing", "Nuclease", "Copy diagnostics", "QC Warnings"):
        header, *values = list(book[name].values)
        assert header[-3:] == ("Reasons", "Role", "Biologically eligible")
        for row in values:
            sample = next(s for s in samples if s["barcode_id"] == row[4])
            role = sample["sample_role"]
            assert row[-2:] == (role, "Yes" if role == "experimental" else "No · QC only")
    assert {r[-2] for r in list(book["All Results"].values)[1:]} == {s["sample_role"] for s in samples}
    legacy = replace(item, view=item.view.model_copy(deep=True))
    before = project_reports.compare([item, legacy])
    for row in legacy.view.observations:
        row.biological_eligible = None
        row.sample_role = "experimental"
    assert project_reports.compare([item, legacy]) == before
    old = load_workbook(BytesIO(project_reports.workbook([legacy], runs)))
    assert list(old["All Results"].values)[1][-2:] == ("Not recorded", "Not recorded")


@pytest.mark.parametrize("continued", [False, True])
@pytest.mark.parametrize("reason", ["JOB_TIME_LIMIT", "manual", "FAILED", "warning"])
def test_queue_stop_reason_and_remaining_count(tmp_path, monkeypatch, continued, reason):
    app, client, content, *_ = application(tmp_path)
    app.state.uploads.root = tmp_path / "private"
    projects = app.state.projects
    jobs = app.state.jobs
    requests = []
    for i in range(3):
        content.workspace_name = f"job{i}"
        requests.append(reviewed(client, content))
    projects.enqueue(Batch(project="P", jobs=requests))

    def finish(job):
        with jobs.lock:
            first = len(jobs.jobs) == 1
            state, error = "COMPLETED", None
            if first:
                if reason == "warning":
                    job.view.partial_backend_failures = BackendNotice(
                        total_samples=1, affected_samples=1, failures=[]
                    )
                else:
                    state = "FAILED" if reason == "FAILED" else "CANCELLED"
                    if reason != "manual":
                        error = ErrorDetail(code=reason, message=reason, detail="")
            os.close(job.lease_fd)
            jobs._finish(job, state, error)
            jobs.active = None

    monkeypatch.setattr(jobs, "_supervise", finish)
    projects.control(Command(action="start", keep_going=continued))
    projects.thread.join(20)
    result = projects.status()
    assert not result["running"]
    assert result["history"][0]["reason"] == (reason if reason in ("JOB_TIME_LIMIT", "FAILED") else "")
    if continued and reason != "manual":
        assert not result["queue"] and not result["error"]
        assert [r["state"] for r in result["history"][1:]] == ["COMPLETED"] * 2
    else:
        assert len(result["queue"]) == 2 and len(result["history"]) == 1
        assert reason.lower() in result["error"].lower() and "2" in result["error"]


def test_excluded_catalog_id_case_typo_warns_without_correcting_input():
    book = mixed()
    book.active["B3"] = "4a"
    book.active["B4"] = "4a"  # Separate pool, so this row must not join the warning.
    data = contents(book)
    result = inspect_sheet(data, "", MIXED, target="GeneA")
    assert result["shared_barcodes"] == [
        dict(pool="T-01", targets=["GeneA", "GeneB"], rows=[2, 3], barcodes=["4A", "4a"])
    ]
    assert result["pools"][0]["samples"][0]["barcode_id"] == "4A"
    invalid = inspect_sheet(data, "", MIXED, target="GeneB")
    assert invalid["pools"] == []
    assert any(e["row"] == 3 and e["field"] == "barcode_id" and "4a" in e["message"] for e in invalid["errors"])
