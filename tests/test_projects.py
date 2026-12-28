"""Regression coverage for local automation and snapshot-bound reporting."""

from io import BytesIO
from zipfile import ZipFile
import os

import pytest
from openpyxl import Workbook, load_workbook
from fastapi.testclient import TestClient

from m11b_helpers import application, reviewed
from test_m7 import case
from test_gui import ready, open_view
from gui_helpers import fingerprint
from peanalyzer.gui.app import create_app
from peanalyzer.gui.execution import RuntimeSettings
from peanalyzer.gui.project_import import inspect_sheet
from peanalyzer.gui.project_api import Batch, Command
from peanalyzer.gui import project_reports

API = "/api/v1/projects/"


def workbook():
    b = Workbook()
    b.active.title = "AmpSeq"
    b.active.append(["Pool", "Code", "Sample", "Edit", "Group", "Day", "Bio"])
    b.active.append(["T-01", "4A", "first", "editor", "condition", 1, "1"])
    b.active.append(["T-02", "4A", "second", "editor", "condition", 1, "1"])
    return b


def contents(b):
    buf = BytesIO()
    b.save(buf)
    return buf.getvalue()


MAPPING = dict(
    pool_id="Pool",
    barcode_id="Code",
    sample_name="Sample",
    editor="Edit",
    treatment="Group",
    dpi="Day",
    biological_replicate="Bio",
)


def test_map_only_complete_pools():
    b = workbook()
    result = inspect_sheet(contents(b), "AmpSeq", MAPPING)
    assert not result["errors"], result
    assert [p["id"] for p in result["pools"]] == ["T-01", "T-02"]
    b.active["A3"] = "T-01"
    bad = inspect_sheet(contents(b), "AmpSeq", MAPPING)
    assert bad["errors"] and not bad["pools"]
    b.active["A3"] = "T-02"
    b.active["D2"] = "=1+1"
    bad = inspect_sheet(contents(b), "AmpSeq", MAPPING)
    assert bad["errors"][0]["row"] == 2 and not bad["pools"]


def test_mapping_rejects_ambiguous_and_hidden_columns():
    b = workbook()
    with pytest.raises(ValueError):
        inspect_sheet(contents(b), "", dict(MAPPING, pool_id="Code"))
    b.active.column_dimensions["A"].hidden = True
    with pytest.raises(ValueError):
        inspect_sheet(contents(b), "", MAPPING)


def test_project_auth_and_template_versioning(tmp_path):
    app, c, content, _, _ = application(tmp_path)
    app.state.uploads.root = tmp_path / "private"
    assert c.get(API + "library", headers={"X-Viewer-Token": "bad"}).status_code == 401
    for i in [1, 2]:
        result = c.post(
            API + "templates",
            json=dict(project="Lab", name="study", content=content.model_dump(), notes=""),
        )
        assert result.status_code == 200, result.text
        assert result.json()["version"] == i
        for key in ("r1", "r2", "demux", "output_root", "workspace_name"):
            assert not result.json()["content"][key]
    with app.state.projects.data(True) as data:
        data["templates"][0]["content"]["targets"][0]["target_name"] = "altered"
    assert c.get(API + "library").status_code == 409


def test_queue_atomic_reorder_rebind_and_reject_changed_input(tmp_path, monkeypatch):
    app, c, content, opts, out = application(tmp_path)
    app.state.uploads.root = tmp_path / "private"
    first = reviewed(c, content)
    assert c.post(API + "queue", json=dict(project="P", jobs=[first, first])).status_code == 409
    assert not c.get(API + "queue").json()["queue"]
    content.workspace_name = "second"
    second = reviewed(c, content)
    rows = c.post(API + "queue", json=dict(project="P", jobs=[first, second])).json()["queue"]
    assert len(rows) == 2 and "content" not in rows[0] and not app.state.jobs.jobs
    other = create_app(
        setup_files=[opts["r1"], opts["r2"]],
        setup_output_roots=[out],
        runtime=RuntimeSettings(),
        upload_root=tmp_path / "private",
    )
    projects = other.state.projects
    assert projects.status()["paused"]
    projects.control(Command(action="up", id=rows[1]["id"]))
    assert projects.status()["queue"][0]["id"] == rows[1]["id"]
    with projects.data() as state:
        row = state["queue"][0]
    calls = []
    monkeypatch.setattr(other.state.jobs, "submit", calls.append)
    projects.dispatch(row)
    assert calls[0].scientific_identity_sha256 == second["scientific_identity_sha256"]
    opts["r1"].write_bytes(b"changed")
    projects.control(Command(action="start"))
    projects.thread.join(15)
    state = projects.status()
    assert state["history"][0]["state"] == "REJECTED" and len(calls) == 1, state
    assert len(state["queue"]) == 1 and not list(out.iterdir())


def test_queue_serial_and_interrupt(tmp_path, monkeypatch):
    app, c, content, opts, out = application(tmp_path)
    app.state.uploads.root = tmp_path / "private"
    projects = app.state.projects
    jobs = []
    for i in range(3):
        content.workspace_name = f"output{i}"
        jobs.append(reviewed(c, content))
    projects.enqueue(Batch(project="P", jobs=jobs))

    def finish(job):
        store = app.state.jobs
        with store.lock:
            assert store.active == job.view.job_id
            os.close(job.lease_fd)
            store._finish(job, "FAILED")
            store.active = None

    monkeypatch.setattr(app.state.jobs, "_supervise", finish)
    projects.control(Command(action="start"))
    projects.thread.join(15)
    assert len(projects.status()["queue"]) == 2
    with projects.data(True) as state:
        state["queue"][0]["state"] = "RUNNING"
    projects.control(Command(action="start"))
    projects.thread.join(15)
    assert projects.status()["history"][-1]["state"] == "INTERRUPTED"
    assert len(app.state.jobs.jobs) == 1
    history = projects.status()["history"][0]
    assert "recipe" not in history and "bindings" not in history
    copied = c.get(API + "history/" + history["id"] + "/settings").json()
    assert copied["samples"] == content.model_dump()["samples"]
    assert all(not copied[k] for k in ("r1", "r2", "demux", "output_root", "workspace_name"))
    projects.control(Command(action="start", keep_going=True))
    projects.thread.join(15)
    assert [j["state"] for j in projects.status()["history"]] == ["FAILED", "INTERRUPTED", "FAILED"]


def test_verified_project_reports_and_change_detection(ready, tmp_path):
    original = fingerprint(ready)
    app = create_app([("Example", ready)], token="secret", upload_root=tmp_path / "private")
    c = TestClient(app, base_url="http://127.0.0.1", headers={"X-Viewer-Token": "secret"})
    view = open_view(c).json()
    wid = view["workspace_id"]
    tag = dict(workspace_id=wid, project="P", notes="=1+2", date="2026-12-03")
    assert c.post(API + "register", json=tag).json() == view["snapshot_id"]
    assert c.post(API + "register", json=tag).status_code == 200
    assert len(c.get(API + "library").json()["runs"]) == 1
    selection = dict(project="P", snapshots=[view["snapshot_id"]])
    response = c.post(API + "report/summary", json=selection)
    assert response.status_code == 200, response.text[:400]
    book = load_workbook(BytesIO(response.content))
    assert book["Dashboard"]["I2"].data_type == "s"
    assert book["All Results"].max_row == len(view["observations"]) + 1
    assert c.post(API + "report/storage", json=selection).json()["bytes"] > 0
    with ZipFile(BytesIO(c.post(API + "report/archive", json=selection).content)) as z:
        assert "workflow_manifest.json" in z.namelist()
    item = app.state.store.opened[wid]
    assert not project_reports.compare([item, item])["differences"]
    assert fingerprint(ready) == original
    (ready / "new.txt").write_text("unexpected")
    assert c.post(API + "report/summary", json=selection).status_code == 409


def test_completed_job_history_and_immutable_retry(ready, tmp_path, monkeypatch):
    app, client, content, _, _ = application(tmp_path / "session")
    app.state.uploads.root = tmp_path / "private"
    store = app.state.store
    result = store.register_completed("Verified", ready)
    projects = app.state.projects

    def finish(job):
        jobs = app.state.jobs
        with jobs.lock:
            job.view.workspace_id = result.workspace_id
            os.close(job.lease_fd)
            jobs._finish(job, "COMPLETED")
            jobs.active = None

    monkeypatch.setattr(app.state.jobs, "_supervise", finish)
    projects.enqueue(Batch(project="Lab", jobs=[reviewed(client, content)]))
    projects.control(Command(action="start"))
    projects.thread.join(20)
    state = projects.status()
    assert not state["queue"] and not state["error"], state
    assert state["history"][0]["state"] == "COMPLETED"
    index = client.get(API + "library").json()
    assert index["runs"][0]["snapshot"] == result.snapshot_id
    content.workspace_name = "fresh"
    projects.enqueue(Batch(project="Lab", jobs=[reviewed(client, content)]))
    assert projects.status()["queue"][0]["repeat"]
    with projects.data(True) as db:
        db["history"][0]["recipe"]["analysis_name"] = "tampered"
    assert client.get(API + "history/" + state["history"][0]["id"] + "/settings").status_code == 409


def test_project_reports_require_matching_project_and_snapshot(ready, tmp_path):
    app = create_app([("Report", ready)], token="token", upload_root=tmp_path / "private")
    client = TestClient(app, base_url="http://127.0.0.1", headers={"X-Viewer-Token": "token"})
    view = open_view(client).json()
    tag = dict(workspace_id=view["workspace_id"], project="First", notes="", date="2026-12-01")
    assert client.post(API + "register", json=tag).status_code == 200
    assert client.post(API + "register", json=dict(tag, project="Second")).status_code == 409
    snapshot = view["snapshot_id"]
    for project, ids in [("First", [snapshot, snapshot]), ("Second", [snapshot]), ("First", ["unknown"])]:
        assert client.post(API + "report/summary", json=dict(project=project, snapshots=ids)).status_code == 409
    assert client.post(
        API + "plot/" + view["workspace_id"],
        json=dict(series="unknown", format="svg", style="dot", color="#000000", reverse=False),
    ).status_code == 409


def test_project_header_offset_and_extra_tabs_keep_original_coordinates():
    from peanalyzer.gui.sample_workbook import inspect_zip

    book = workbook()
    book.create_sheet("History", 0)
    book.create_sheet("Notes", 0)
    sheet = book["AmpSeq"]
    sheet.insert_rows(1, 3)
    sheet["A1"] = "Run notes"
    data = contents(book)
    with pytest.raises(ValueError, match="Unsupported workbook part"):
        inspect_zip(data)
    result = inspect_sheet(data, "AmpSeq", MAPPING, header_row=4)
    assert [p["rows"] for p in result["pools"]] == [[5], [6]]
    sheet["G6"] = "=1+1"
    bad = inspect_sheet(contents(book), "AmpSeq", MAPPING, header_row=4)
    assert bad["errors"][0]["row"] == 6 and not bad["pools"]
    for offset in (0, 51):
        with pytest.raises(ValueError, match="header row"):
            inspect_sheet(data, "AmpSeq", MAPPING, header_row=offset)
