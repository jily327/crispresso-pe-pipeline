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
import time

_current = ContextVar('jade_invocation', default=None)
_deferred = ContextVar('jade_publication', default=None)


def capacity(requested):
    if type(requested) is not int or requested not in (1, 2, 4, 8):
        raise ValueError('Workers must be 1, 2, 4 or 8')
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
    try:
        mem = min(mem, int((cg/'memory.max').read_text()) - int((cg/'memory.current').read_text()))
    except (OSError, ValueError):
        pass
    slots = max(1, (mem - 512*1024**2)//(2*1024**3))
    limits = [name for name, bound in [('CPU quota', cpu), ('memory budget', slots)] if bound < requested]
    return min(requested, cpu, slots), limits


def cached_geometry(targets, options, compute):
    run = _current.get()
    if run is None or not run.cache or set(options) - {'min_distinguishing_sites','reference_only'}:
        return compute()
    key = (tuple(t.model_dump_json() for t in targets), repr(sorted(options.items())))
    with run.lock:
        if key in run.entries:
            run.hits += 1
            return deepcopy(run.entries[key])
        run.misses += 1
        result = compute()
        if len(run.entries) < 16 and len(repr(result)) + len(repr(key)) < 1_000_000:
            run.entries[key] = deepcopy(result)
        return result


def backend_run(*args, **kwargs):
    run = _current.get()
    if run is None:
        return subprocess.run(*args, **kwargs)
    if run.stop.is_set():
        raise InterruptedError('Cancelled')
    start = time.monotonic()
    env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')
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
        self.workers, self.limits = capacity(workers)
        self.requested, self.cache = workers, cache
        self.start, self.cpu = clock_start or (time.monotonic(), time.process_time())
        self.setup_seconds = time.monotonic() - self.start
        self.entries, self.times, self.pending = {}, {}, {}
        self.hits = self.misses = self.backend_failed = 0
        self.backend = self.supplement = 0.
        self.lock, self.stop = Lock(), Event()
        self.pool = ThreadPoolExecutor(max_workers=self.workers)
        self.token = _current.set(self)
        self.failed = []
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
            action()
        return result

    def finish(self):
        self.stop.set()
        self.pool.shutdown(wait=True, cancel_futures=True)
        _current.reset(self.token)
        wall = time.monotonic()-self.start
        cpu = time.process_time()-self.cpu
        stages = {k:sum(v for name,v in self.times.items() if name.split('::')[0]==k)
                  for k in ('demux','analysis','routing','metrics','statistics','report')}
        return dict(wall_seconds=wall, setup_seconds=self.setup_seconds, cumulative_stage_seconds=stages,
            wall_scope="workflow including validation and backend probe, excluding subsequent Excel export",
            excel_timing_source="jade-reporting.json", job_seconds=self.times,
            backend_cumulative_seconds=self.backend, supplementary_seconds=self.supplement, supplementary_scope="prepared exact products, evidence and observability (cumulative)",
            host_python=dict(cpu_seconds=cpu, cpu_percent=100*cpu/wall,
                             process_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),
            docker_cpu_seconds=None, docker_peak_memory_bytes=None, requested_workers=self.requested,
            effective_workers=self.peak, worker_limit=self.workers, limits=self.limits, failed_jobs=self.failed,
            backend_failures=self.backend_failed, retries=0,
            geometry_cache=dict(enabled=self.cache,hits=self.hits,misses=self.misses))
