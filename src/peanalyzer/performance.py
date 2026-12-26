"""Invocation-local scheduling, bounded geometry cache and observational timing."""
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path
from threading import Event, Lock
import os
import resource
from contextlib import contextmanager
import subprocess
import tempfile
import json
from peanalyzer.telemetry import FD_ENV, summary
import time

_current = ContextVar('jade_invocation', default=None)
_deferred = ContextVar('jade_publication', default=None)


def validate_workers(requested):
    if type(requested) is not int or requested not in (1, 2, 4, 8):
        raise ValueError('Workers must be 1, 2, 4 or 8')


def capacity(requested, *, inventory=None):
    validate_workers(requested)
    cpu = len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else os.cpu_count() or 1
    mem = os.sysconf('SC_AVPHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
    # Available accounts for reclaimable filesystem cache on Linux / WSL.
    try:
        available = next(line for line in Path('/proc/meminfo').read_text().splitlines()
                         if line.startswith('MemAvailable:'))
        mem = max(mem,int(available.split()[1])*1024)
    except (OSError,StopIteration,ValueError):
        pass
    cg = Path('/sys/fs/cgroup')
    try:
        quota, period = (cg/'cpu.max').read_text().split()
        cpu = min(cpu, max(1, int(quota)//int(period)))
    except (OSError, ValueError):
        pass
    limit = None
    try:
        limit = int((cg/'memory.max').read_text())
        mem = min(mem, limit - int((cg/'memory.current').read_text()))
    except (OSError, ValueError):
        pass
    if inventory is not None:
        inventory.update(available_cpus=cpu, memory_limit_bytes=limit,
                         available_memory_bytes=max(0,mem), memory_reserve_bytes=512*1024**2,
                         estimated_bytes_per_worker=2*1024**3)
    slots = max(1, (mem - 512*1024**2)//(2*1024**3))
    limits = [name for name, bound in [('CPU quota', cpu), ('memory budget', slots)] if bound < requested]
    return min(requested, cpu, slots), limits


# A final audit (including a standalone viewer open) must start with no
# conclusions from execution. Workers share only their own Invocation's set.
_audit_checks = ContextVar('jade_audit_checks', default=None)


@contextmanager
def fresh_record_checks():
    token = _audit_checks.set(set())
    try:
        yield
    finally:
        _audit_checks.reset(token)


@contextmanager
def record_check(kind, key):
    """Reuse only successful record checks, after fresh compressed-byte hashes.

    No path, timestamp, parsed object or read data is trusted as a cache hit.
    Concurrent cold misses can both verify, without holding a lock across I/O.
    """
    run = _current.get()
    checks = _audit_checks.get()
    if run is not None:
        if checks is None:
            checks = run.record_checks
        if not run.cache:
            checks = None
    identity = (kind, key)
    if run is None:
        hit = checks is not None and identity in checks
    else:
        with run.lock:
            hit = checks is not None and identity in checks
            run.record_stats[kind + ('_reused' if hit else '_parsed')] += 1
    if hit:
        yield False
        return
    yield True
    # Reached only after exhaustive parsing and successful count/comparison.
    if checks is not None:
        if run is None:
            checks.add(identity)
        else:
            with run.lock:
                checks.add(identity)


@contextmanager
def analysis_verification_time():
    run = _current.get()
    if run is None:
        yield
        return
    start = time.monotonic()
    try:
        yield
    finally:
        with run.lock:
            run.record_stats['analysis_calls'] += 1
            run.record_stats['analysis_cumulative_seconds'] += time.monotonic() - start


def routing_cache_enabled():
    run = _current.get()
    return run is not None and run.cache


def record_routing_cache(cache):
    run = _current.get()
    if run is not None:
        with run.lock:
            for name in ('hits', 'misses', 'bypasses'):
                run.routing_stats[name] += getattr(cache, name)


def cached_geometry(targets, options, compute):
    run = _current.get()
    if run is None or not run.cache or set(options) - {'min_distinguishing_sites','reference_only'}:
        return compute()
    key = (tuple(t.model_dump_json() for t in targets), repr(sorted(options.items())))
    with run.lock:
        entry = run.entries.get(key)
        if entry is not None:
            run.hits += 1
        else:
            run.misses += 1
    # No user code, alignment or deep copying under the shared publication lock.
    if entry is not None:
        return deepcopy(entry)
    result = compute()
    if len(repr(result)) + len(repr(key)) < 1_000_000:
        entry = deepcopy(result)
        with run.lock:
            if len(run.entries)<16:
                run.entries.setdefault(key, entry)
    return result


def backend_run(*args, **kwargs):
    run = _current.get()
    if run is None:
        return subprocess.run(*args, **kwargs)
    if run.stop.is_set():
        raise InterruptedError('Cancelled')
    start = time.monotonic()
    env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
    log = None
    env.pop(FD_ENV,None)
    if args and Path(args[0][0]).resolve().name == 'peanalyzer-crispresso':
        try:
            log = tempfile.TemporaryFile()
            env[FD_ENV] = str(log.fileno())
            kwargs['pass_fds'] = (log.fileno(),)
        except OSError:
            pass
    try:
        with subprocess.Popen(*args, env=env, **{k:v for k,v in kwargs.items() if k!='check'}) as proc:
            try:
                while proc.poll() is None:
                    if run.stop.wait(.1):
                        raise InterruptedError('Cancelled')
            except BaseException:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(10)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                raise
            if proc.returncode:
                with run.lock:
                    run.backend_failed += 1
            return subprocess.CompletedProcess(proc.args, proc.returncode)
    finally:
        if log is not None:
            try:
                with log:
                    log.seek(0)
                    record = json.loads(log.read(524288))
                    summary([record])
                with run.lock:
                    run.telemetry.append(record)
            except Exception:
                pass
        with run.lock:
            run.backend += time.monotonic() - start


@contextmanager
def supplement_time():
    run = _current.get()
    start = time.monotonic()
    try:
        yield
    finally:
        if run is not None:
            with run.lock:
                run.supplement += time.monotonic()-start


def publish(action):
    queue = _deferred.get()
    if queue is None:
        return action()
    queue.append(action)


class Invocation:
    def __init__(self, workers, cache, *, clock_start=None):
        self.telemetry, self.resources = [], {}
        self.workers, self.limits = capacity(workers,inventory=self.resources)
        self.children = resource.getrusage(resource.RUSAGE_CHILDREN)
        self.publication = self.verification = 0.
        self.requested, self.cache = workers, cache
        self.start, self.cpu = clock_start or (time.monotonic(), time.process_time())
        self.setup_seconds = time.monotonic() - self.start
        self.entries, self.times, self.pending = {}, {}, {}
        self.routing_stats = dict(enabled=cache, hits=0, misses=0, bypasses=0)
        self.record_checks = set()
        self.record_stats = dict(enabled=cache, analysis_calls=0, analysis_cumulative_seconds=0.,
                                 demux_parsed=0, demux_reused=0, prepared_parsed=0, prepared_reused=0)
        self.hits = self.misses = self.backend_failed = 0
        self.backend = self.supplement = 0.
        self.lock, self.stop = Lock(), Event()
        self.pool = ThreadPoolExecutor(max_workers=self.workers)
        self.token = _current.set(self)
        self.failed = []
        self.probe, self.probe_reuses = None, 0
        self.started = 0
        self.busy = self.peak = 0

    def compute(self, fn, node, *args):
        start = time.monotonic()
        if getattr(node,'stage_kind',None)=='metrics':
            with self.lock:
                self.started += 1
                self.busy += 1
                self.peak=max(self.peak,self.busy)
        token = _current.set(self)
        try:
            return fn(node, *args)
        finally:
            _current.reset(token)
            with self.lock:
                if getattr(node,'stage_kind',None)=='metrics':
                    self.busy -= 1
                self.times[node.stage_id] = time.monotonic()-start

    def prepare(self, fn, node):
        actions = []
        token = _deferred.set(actions)
        try:
            return self.compute(fn, node), actions
        finally:
            _deferred.reset(token)

    def schedule(self, nodes, fn, observe):
        for node in nodes:
            if node.stage_id in self.pending:
                raise ValueError('Duplicate stage')
            def work(n=node):
                observe('RUNNING', n)
                result = self.prepare(fn, n)
                observe("METRICS_PREPARED", n)
                return result
            self.pending[node.stage_id] = self.pool.submit(work)

    def receive(self, node):
        result, actions = self.pending.pop(node.stage_id).result()
        for action in actions:
            start = time.monotonic()
            action()
            self.publication += time.monotonic()-start
        return result

    def finish(self):
        self.stop.set()
        self.pool.shutdown(wait=True, cancel_futures=True)
        _current.reset(self.token)
        wall = time.monotonic()-self.start
        cpu = time.process_time()-self.cpu
        stages = {k:sum(v for name,v in self.times.items() if name.split('::')[0]==k)
                  for k in ('demux','analysis','routing','metrics','statistics','report')}
        children = resource.getrusage(resource.RUSAGE_CHILDREN)
        child_cpu = (children.ru_utime+children.ru_stime)-(self.children.ru_utime+self.children.ru_stime)
        return dict(wall_seconds=wall, final_verification_seconds=self.verification,
            ordered_publication_seconds=self.publication,
            resources=self.resources, peak_concurrent_jobs=self.peak,
            version_probe_seconds=self.probe[2] if self.probe else None, qualified_probe_reuses=self.probe_reuses,
            children=dict(cpu_seconds=child_cpu, process_lifetime_max_child_rss_kib=children.ru_maxrss or None,
                          scope='Waited child processes after setup, not Docker daemon'), setup_seconds=self.setup_seconds, cumulative_stage_seconds=stages,
            wall_scope="workflow including validation and backend probe, excluding subsequent Excel export",
            excel_timing_source="jade-reporting.json", job_seconds=self.times,
            backend_cumulative_seconds=self.backend, supplementary_seconds=self.supplement, supplementary_scope="prepared exact products, evidence and observability (cumulative)",
            host_python=dict(cpu_seconds=cpu, cpu_percent=100*cpu/wall,
                             process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),
            **summary(self.telemetry), requested_workers=self.requested,
            effective_workers=self.peak, worker_limit=self.workers, limits=self.limits, failed_jobs=self.failed,
            backend_failures=self.backend_failed, retries=0,
            routing_alignment_cache=self.routing_stats, record_verification=self.record_stats,
            geometry_cache=dict(enabled=self.cache,hits=self.hits,misses=self.misses))


# Capture the original version probe for this one workflow. Never share a
# probe between separate workflows, previews, resumes or different executables.
_probes = ContextVar('jade_probe', default=None)


@contextmanager
def capture_probe():
    records = []
    token = _probes.set(records)
    try:
        yield records
    finally:
        _probes.reset(token)


def remember_probe(core, digest, started):
    records = _probes.get()
    if records is not None:
        records.append((core,digest,time.monotonic()-started))


def qualified_core(identity, resolve):
    """Reuse only this install's digest-locked wrapper and exact wheel entry.

    Each container creation still checks the pinned local image, label and ID.
    Unmanaged executables always get a fresh probe.
    """
    from peanalyzer.workflow_storage import sha, WorkflowError
    from peanalyzer.docker_runtime import IMAGE
    import base64
    import sys
    from importlib.metadata import distribution, PackageNotFoundError

    run = _current.get()
    if run is not None and run.probe and identity.runtime_digest == IMAGE:
        core, digest, _ = run.probe
        path = Path(identity.executable)
        expected = Path(sys.executable).parent/'peanalyzer-crispresso'
        if (path == expected and core.path==str(path) and core.version==identity.version
                and digest==identity.executable_sha256):
            if sha(path)!=digest:
                raise WorkflowError('BACKEND_CHANGED','The qualified wrapper changed')
            try:
                wheel=distribution('crispresso-pe-pipeline')
                record=next(f for f in wheel.files or [] if f.name==path.name and f.locate().resolve()==path)
                if (record.hash and record.hash.mode=='sha256' and
                        record.hash.value==base64.urlsafe_b64encode(bytes.fromhex(digest)).decode().rstrip('=')):
                    with run.lock:
                        run.probe_reuses += 1
                    return deepcopy(core)
            except (PackageNotFoundError, StopIteration, OSError, ValueError):
                pass
    return resolve(identity.executable)
