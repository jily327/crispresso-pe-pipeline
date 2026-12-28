"""Authenticated local project tools. File access is restricted to registered capabilities."""

import asyncio
import json
import os
import shutil
import subprocess
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import Request, Response
from pydantic import Field, field_validator

from peanalyzer import __version__
from peanalyzer.gui import project_reports as reports
from peanalyzer.gui.job_models import JobSubmission
from peanalyzer.gui.models import Model
from peanalyzer.gui.process_safety import lease_busy
from peanalyzer.gui.project_import import inspect_sheet
from peanalyzer.gui.project_queue import Projects
from peanalyzer.gui.sample_workbook import receive_workbook
from peanalyzer.gui.setup_models import DraftContent
from peanalyzer.performance import capacity
from peanalyzer.workflow_storage import digest, owned


class Project(Model):
    project: str = Field(min_length=1, max_length=100)

    @field_validator("project")
    @classmethod
    def clean(cls, value):
        if value != value.strip() or not value.isprintable():
            raise ValueError("Use a plain project name.")
        return value


class Batch(Project):
    jobs: list[JobSubmission] = Field(min_length=1, max_length=100)


class Command(Model):
    action: Literal["start", "pause", "up", "remove"]
    id: str = ""
    keep_going: bool = False


class Template(Project):
    name: str = Field(min_length=1, max_length=100)
    notes: str = Field(max_length=1000)
    content: DraftContent
    source: str = Field(default="", max_length=255)
    source_hash: str = Field(default="", pattern="^([a-f0-9]{64})?$")


class Mapping(Project):
    mapping: dict[str, str] = Field(max_length=15)


class Tag(Project):
    workspace_id: str
    notes: str = Field(max_length=2000)
    date: str


class Selection(Project):
    snapshots: list[str] = Field(min_length=1, max_length=100)


class Plot(Model):
    series: str
    format: Literal["svg", "pdf", "png", "tsv"]
    style: Literal["dot", "bar", "box"]
    color: str = Field(pattern="^#[a-fA-F0-9]{6}$")
    reverse: bool


def attachment(data, name):
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="' + name + '"'},
    )


def diagnose(jobs, content):
    from peanalyzer.docker_runtime import IMAGE

    info = {}
    effective, limits = capacity(content.workers, inventory=info)
    info.update(
        package=__version__,
        worker_supported=jobs.available,
        worker_busy=lease_busy(),
        job_limit_minutes=jobs.limit_seconds // 60 or "Disabled",
        requested_workers=content.workers,
        effective_workers=effective,
        limits=limits,
        WSL="microsoft" in os.uname().release.lower(),
        docker_cli=bool(shutil.which("docker")),
    )
    info["backend_on_path"] = bool(jobs.runtime and shutil.which(jobs.runtime.crispresso))
    if info["docker_cli"]:
        try:
            probe = subprocess.run(
                [
                    "docker",
                    "--host=unix:///var/run/docker.sock",
                    "image",
                    "inspect",
                    "--format",
                    "{{json .RepoDigests}}",
                    IMAGE,
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            info["pinned_image_local"] = probe.returncode == 0 and IMAGE in (
                json.loads(probe.stdout) or []
            )
        except (OSError, ValueError, subprocess.TimeoutExpired):
            info["pinned_image_local"] = "Unknown"
    refs = jobs.drafts.references
    for key in ("r1", "r2") if content.input_mode == "run" else ("demux",):
        ref = getattr(content, key)
        if ref:
            path = refs.resolve(ref, "fastq" if key != "demux" else "demux")
            info[key + "_readable"] = os.access(path, os.R_OK)
            if path.is_file():
                info[key + "_bytes"] = path.stat().st_size
        else:
            info[key + "_readable"] = False
    if content.output_root:
        root = refs.resolve(content.output_root, "output_root")
        info.update(
            output_writable=os.access(root, os.W_OK | os.X_OK),
            available_disk_bytes=shutil.disk_usage(root).free,
            output_location="Mounted volume" if root.is_relative_to("/mnt") else "Local filesystem",
        )
        if content.workspace_name and Path(content.workspace_name).name == content.workspace_name:
            info["output_available"] = not owned(root, content.workspace_name).exists()
            info["workspace_lock"] = owned(root, "." + content.workspace_name + ".m7-lock").exists()
    return info


def install(app, jobs, uploads):
    store = jobs.workspaces
    projects = Projects(jobs, uploads)
    app.state.projects = projects
    prefix = "/api/v1/projects"

    @app.post(prefix + "/diagnostics")
    def diagnostics(body: DraftContent):
        return diagnose(jobs, body)

    @app.get(prefix + "/library")
    def library():
        with store.lock:
            paths = {digest(str(path)): key for key, (_, path) in store.registrations.items()}
        with projects.data() as state:
            templates = state["templates"]
            for t in templates:
                if (
                    digest(t["content"]["targets"]) != t["reference"]
                    or digest(t["content"]) != t["checksum"]
                ):
                    raise ValueError("A saved template changed.")
            return dict(
                templates=templates,
                maps=state["maps"],
                runs=[
                    dict(
                        **{k: v for k, v in entry.items() if k != "path_hash"},
                        snapshot=key,
                        registration=paths.get(entry.get("path_hash")),
                    )
                    for key, entry in state["runs"].items()
                ],
            )

    @app.post(prefix + "/templates")
    def save(body: Template):
        draft = body.content.model_copy(deep=True)
        if not draft.targets or not draft.analysis_mode:
            raise ValueError("Select a mode and reference first.")
        draft.r1 = draft.r2 = draft.demux = draft.output_root = None
        draft.workspace_name = ""
        content = draft.model_dump()
        with projects.data(True) as state:
            prior = [
                r for r in state["templates"] if (r["project"], r["name"]) == (body.project, body.name)
            ]
            record = dict(
                project=body.project,
                name=body.name,
                notes=body.notes,
                version=len(prior) + 1,
                content=content,
                reference=digest(content["targets"]),
                checksum=digest(content),
                source=body.source,
                source_hash=body.source_hash,
            )
            state["templates"].append(record)
            return record

    @app.post(prefix + "/mapping")
    def mapping(body: Mapping):
        with projects.data(True) as state:
            state["maps"][body.project] = body.mapping

    @app.post(prefix + "/sheet")
    async def sheet(
        request: Request,
        name: str = "",
        mapping: str = "{}",
        header_row: int = 1,
        target: str = "",
        profile: Literal["qi_hitom_v1", "custom"] = "qi_hitom_v1",
    ):
        data = await receive_workbook(request)
        columns = json.loads(mapping)
        if not isinstance(columns, dict) or not all(isinstance(v, str) for v in columns.values()):
            raise ValueError("Invalid worksheet mapping.")
        try:
            return await asyncio.to_thread(inspect_sheet, data, name, columns, profile, header_row, target)
        except Exception as exc:
            raise ValueError("Unsupported worksheet: " + str(exc)) from exc

    @app.get(prefix + "/queue")
    def queue():
        return projects.status()

    @app.get(prefix + "/history/{entry_id}/settings", response_model=DraftContent)
    def earlier_settings(entry_id: str):
        return projects.recipe(entry_id)

    @app.post(prefix + "/queue")
    def enqueue(body: Batch):
        projects.enqueue(body)
        return projects.status()

    @app.post(prefix + "/control")
    def control(body: Command):
        projects.control(body)
        return projects.status()

    @app.post(prefix + "/register")
    def register(body: Tag):
        date.fromisoformat(body.date)
        with store.lock:
            item = store._checked(body.workspace_id)
            key = item.view.snapshot_id
            with projects.data(True) as state:
                entry = state["runs"].setdefault(key, {})
                if entry.get("project", body.project) != body.project:
                    raise ValueError("This snapshot is already assigned to a different project.")
                entry.update(
                    **reports.metadata(item),
                    path_hash=digest(str(item.root)),
                    project=body.project,
                    date=body.date,
                    notes=body.notes,
                )
                return key

    @app.get(prefix + "/timing/{workspace_id}")
    def timing(workspace_id: str):
        with store.lock:
            return reports.timing(store._checked(workspace_id))

    @app.post(prefix + "/plot/{workspace_id}")
    def plot(workspace_id: str, body: Plot):
        with store.lock:
            item = store._checked(workspace_id)
        data = reports.figure(item, body)
        store.check(workspace_id)
        return attachment(data, "JADE_series." + body.format)

    @app.post(prefix + "/report/{kind}")
    def report(kind: Literal["summary", "compare", "storage", "archive"], body: Selection):
        with projects.data() as state:
            runs = state["runs"]
        if len(set(body.snapshots)) != len(body.snapshots):
            raise ValueError("Duplicate selection.")
        with store.lock:
            opened = {item.view.snapshot_id: item for item in store.opened.values()}
            paths = {digest(str(path)): key for key, (_, path) in store.registrations.items()}
        items = []
        for key in body.snapshots:
            if key not in runs or runs[key]["project"] != body.project:
                raise ValueError("Select results from one project.")
            item = opened.get(key)
            if item is None:
                registration = paths.get(runs[key].get("path_hash"))
                if not registration:
                    raise ValueError("Register the original workspace with the launcher first.")
                item, _ = store._prepare(registration)
            if item.view.snapshot_id != key:
                raise ValueError("Snapshot changed. Review the new result separately.")
            store._assert_unchanged(item)
            items.append(item)
        if kind == "summary":
            result = attachment(reports.workbook(items, runs), "JADE_Project_Summary.xlsx")
        elif kind == "compare":
            result = reports.compare(items)
        elif kind == "storage":
            result = reports.storage(items)
        else:
            if len(items) != 1:
                raise ValueError("Choose a single workspace.")
            result = attachment(reports.archive(items[0]), "JADE_workspace.zip")
        for item in items:
            store._assert_unchanged(item)
        return result
