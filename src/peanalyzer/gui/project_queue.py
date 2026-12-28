"""Durable local metadata and explicit serial dispatch through the existing job supervisor."""

import fcntl
import json
import os
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager

from peanalyzer import __version__
from peanalyzer.gui.job_models import JobSubmission
from peanalyzer.gui.jobs import timestamp
from peanalyzer.gui.setup_models import DraftContent, DraftPatch, SetupFile
from peanalyzer.workflow_storage import digest, no_symlinks


class Projects:
    def __init__(self, jobs, uploads):
        self.jobs = jobs
        self.uploads = uploads
        self.lock = threading.RLock()
        self.pause = threading.Event()
        self.pause.set()
        self.thread = None
        self.error = ""

    @contextmanager
    def data(self, write=False, *, summary=False):
        # Lazy creation keeps the ordinary viewer and single-run path stateless.
        fd = self.uploads.root_fd()
        os.close(fd)
        path = no_symlinks(self.uploads.root / "projects-v1.sqlite3")
        with self.lock:
            db = sqlite3.connect(path, timeout=5)
            try:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS library (id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
                )
                if write:
                    db.execute("BEGIN IMMEDIATE")
                # Polling reads a small, transactionally updated public projection.
                if summary:
                    row = db.execute("SELECT data FROM library WHERE id=2").fetchone()
                    yield json.loads(row[0]) if row else dict(queue=[], history=[])
                    return
                row = db.execute("SELECT data FROM library WHERE id=1").fetchone()
                state = (
                    json.loads(row[0])
                    if row
                    else dict(templates=[], queue=[], history=[], maps={}, runs={})
                )
                yield state
                if write:
                    db.execute("INSERT OR REPLACE INTO library VALUES(1,?)", (json.dumps(state),))
                    db.execute(
                        "INSERT OR REPLACE INTO library VALUES(2,?)", (json.dumps(self.summary(state)),)
                    )
                    db.commit()
            finally:
                db.close()

    @staticmethod
    def summary(state):
        def public(row):
            fields = (
                "id",
                "name",
                "state",
                "target",
                "project",
                "output",
                "job_id",
                "seconds",
                "reason",
                "warning",
                "repeat",
                "started",
                "ended",
                "reference",
            )
            return {k: row[k] for k in fields if k in row}

        return dict(
            queue=list(map(public, state["queue"])), history=list(map(public, state["history"][-100:]))
        )

    def status(self):
        with self.data(summary=True) as state:
            for row in [*state["queue"], *state["history"]]:
                if row.get("job_id") not in self.jobs.jobs:
                    row.pop("job_id", None)
            return dict(
                **state,
                running=bool(self.thread and self.thread.is_alive()),
                paused=self.pause.is_set(),
                error=self.error,
            )

    @staticmethod
    def history_entry(row):
        # A retry always creates a fresh draft with no input or destination capability.
        entry = {k: v for k, v in row.items() if k not in ("signature", "bindings", "request", "content")}
        recipe = DraftContent.model_validate(row["content"])
        recipe.r1 = recipe.r2 = recipe.demux = recipe.output_root = None
        recipe.workspace_name = ""
        entry["recipe"] = recipe.model_dump()
        entry["recipe_hash"] = digest(entry["recipe"])
        return entry

    def recipe(self, key):
        with self.data() as state:
            row = next((r for r in state["history"] if r["id"] == key), None)
            if not row or "recipe" not in row or digest(row["recipe"]) != row.get("recipe_hash"):
                raise ValueError("The saved settings are unavailable or have changed.")
            return DraftContent.model_validate(row["recipe"])

    def enqueue(self, batch):
        drafts = self.jobs.drafts
        additions = []
        with drafts.lock:
            for request in batch.jobs:
                view = drafts.check(request.draft_id, request.revision)
                drafts.editable(view.draft_id)
                preview = drafts.preview(view.draft_id, view.revision)
                if (
                    preview.plan_identity_sha256 != request.plan_identity_sha256
                    or preview.scientific_identity_sha256 != request.scientific_identity_sha256
                    or not preview.output_proposal
                ):
                    raise ValueError("Review every destination and identity before queueing.")
                refs = drafts.references
                bindings = {}
                for role in ("r1", "r2", "demux", "output_root"):
                    key = getattr(view.content, role)
                    if key:
                        bindings[role] = dict(
                            entry=refs.entries[key].model_dump(), path_hash=digest(str(refs.paths[key]))
                        )
                additions.append(
                    dict(
                        id=uuid.uuid4().hex,
                        project=batch.project,
                        name=preview.analysis_name,
                        target=preview.target_name,
                        output=preview.output_proposal,
                        version=__version__,
                        key=digest([bindings["output_root"]["path_hash"], view.content.workspace_name]),
                        state="QUEUED",
                        content=view.content.model_dump(),
                        signature=drafts.identities[view.draft_id],
                        request=request.model_dump(),
                        bindings=bindings,
                        science=request.scientific_identity_sha256,
                        reference=digest([t.model_dump() for t in view.content.targets]),
                    )
                )
        with self.data(True) as state:
            rows = state["queue"] + additions
            if len(rows) > 100 or len({r["key"] for r in rows}) != len(rows):
                raise ValueError("Use distinct new outputs and at most 100 pending jobs.")
            seen = {r["science"] for r in state["history"] if r["state"] == "COMPLETED"}
            seen.update(r["science"] for r in state["queue"])
            for row in additions:
                row["repeat"] = row["science"] in seen
                seen.add(row["science"])
            state["queue"] = rows

    def dispatch(self, row):
        # Capabilities are ephemeral. Rebind only launcher registrations or owned uploads.
        drafts = self.jobs.drafts
        refs = drafts.references
        if row["version"] != __version__:
            raise ValueError("Recreate this draft with the current release.")
        with drafts.lock:
            content = DraftContent.model_validate(row["content"])
            for role, binding in row["bindings"].items():
                entry = SetupFile.model_validate(binding["entry"])
                matches = [
                    key
                    for key, path in refs.paths.items()
                    if refs.entries[key].kind == entry.kind and digest(str(path)) == binding["path_hash"]
                ]
                if (
                    not matches
                    and entry.origin == "upload"
                    and re.fullmatch("[0-9a-f]{32}", entry.file_id)
                ):
                    leaf = "input.fastq.gz" if entry.label.lower().endswith(".gz") else "input.fastq"
                    path = self.uploads.root / entry.file_id / leaf
                    if digest(str(path)) == binding["path_hash"]:
                        refs.register_upload(path, entry)
                        matches = [entry.file_id]
                if len(matches) != 1:
                    raise ValueError("Re-register the exact original inputs and output root.")
                setattr(content, role, matches[0])
            request = JobSubmission.model_validate(row["request"])
            if (
                request.draft_id not in drafts.drafts
                or request.draft_id in drafts.frozen
                or (
                    drafts.get(request.draft_id).content != content
                    or drafts.get(request.draft_id).revision != request.revision
                )
            ):
                view = drafts.create()
                view = drafts.patch(view.draft_id, DraftPatch(revision=0, content=content))
                drafts.validate(view.draft_id, view.revision)
                request.draft_id, request.revision = view.draft_id, view.revision
            if drafts.identities.get(request.draft_id) != row["signature"]:
                raise ValueError("Inputs or output identity changed.")
        return self.jobs.submit(request)

    def control(self, command):
        with self.lock:
            if command.action == "start":
                if self.thread and self.thread.is_alive():
                    raise ValueError("Queue is already running.")
                if self.jobs.active is not None:
                    raise ValueError("Wait for the current analysis to finish.")
                if not self.jobs.available or self.jobs.closing:
                    raise ValueError("A configured runtime is required.")
                self.pause.clear()
                self.error = ""
                self.thread = threading.Thread(target=self.run, args=(command.keep_going,), daemon=True)
                self.thread.start()
            elif command.action == "pause":
                self.pause.set()
            else:
                with self.data(True) as state:
                    rows = state["queue"]
                    index = next((i for i, r in enumerate(rows) if r["id"] == command.id), None)
                    if index is None or rows[index]["state"] != "QUEUED":
                        raise ValueError("Only waiting jobs can be moved or removed.")
                    if command.action == "remove":
                        rows.pop(index)
                    elif index and rows[index - 1]["state"] == "QUEUED":
                        rows[index - 1], rows[index] = rows[index], rows[index - 1]

    def run(self, keep_going):
        try:
            with no_symlinks(self.uploads.root / "queue.lock").open("a") as lease:
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                while not self.pause.is_set() and not self.jobs.closing:
                    if self.jobs.active is not None:
                        self.error = "A separate run is active. Restart the queue after it finishes."
                        return
                    with self.data(True) as state:
                        if not state["queue"] or self.pause.is_set():
                            return
                        row = state["queue"][0]
                        if row["state"] != "QUEUED":
                            # The previous server stopped mid-job. Never resubmit it.
                            row.update(state="INTERRUPTED", ended=timestamp())
                            state["history"].append(self.history_entry(state["queue"].pop(0)))
                            self.error = "Review the interrupted output in Recovery before continuing."
                            return
                        row.update(state="STARTING", started=timestamp())
                    try:
                        job = self.dispatch(row)
                    except Exception as exc:
                        if getattr(exc, "code", "") == "WORKER_BUSY":
                            with self.data(True) as state:
                                state["queue"][0].update(state="QUEUED")
                            self.error = "The worker is busy. No queued job was lost."
                            return
                        row.update(
                            state="REJECTED",
                            reason=getattr(exc, "code", "Input or destination changed. Review again."),
                        )
                    else:
                        row.update(state="RUNNING", job_id=job.job_id)
                        with self.data(True) as state:
                            state["queue"][0] = row
                        self.jobs.jobs[job.job_id].thread.join()
                        result = self.jobs.get(job.job_id)
                        row.update(
                            state=result.state,
                            seconds=result.elapsed_seconds,
                            warning=bool(result.partial_backend_failures),
                            reason=result.error.code if result.error else "",
                        )
                        if result.workspace_id:
                            with self.jobs.workspaces.lock:
                                item = self.jobs.workspaces.opened.get(result.workspace_id)
                                if item:
                                    row["snapshot"] = item.view.snapshot_id
                                    from peanalyzer.gui.project_reports import metadata

                                    meta = dict(**metadata(item), path_hash=digest(str(item.root)))
                    row["ended"] = timestamp()
                    with self.data(True) as state:
                        state["queue"].pop(0)
                        state["history"].append(self.history_entry(row))
                        if row.get("snapshot"):
                            state["runs"].setdefault(
                                row["snapshot"],
                                dict(
                                    **meta,
                                    project=row["project"],
                                    notes="",
                                    date=row["ended"][:10],
                                    reference=row["reference"],
                                ),
                            )
                        remaining = len(state["queue"])
                    manual = row["state"] == "CANCELLED" and row.get("reason") != "JOB_TIME_LIMIT"
                    if manual or (not keep_going and (row["state"] != "COMPLETED" or row.get("warning"))):
                        if remaining:
                            if manual:
                                reason = "Manual cancellation"
                            elif row.get("reason") == "JOB_TIME_LIMIT":
                                reason = "the job time limit (JOB_TIME_LIMIT)"
                            elif row.get("warning"):
                                reason = "Backend warning"
                            else:
                                reason = row.get("reason") or row["state"]
                            self.error = f"Queue paused after {reason}. Jobs remaining: {remaining}."
                        return
        except Exception as exc:
            self.error = str(exc)
        finally:
            self.pause.set()
