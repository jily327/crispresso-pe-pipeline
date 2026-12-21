"""Best effort observation of a single verified, immutable Docker ID.

Only a guarded wrapper gets the inherited anonymous descriptor. Telemetry is
never an input to scientific validation or to permission to stop a container.
"""
import json
import os
import stat
import threading
import time

FD_ENV = 'JADE_STATS_FD'


class Monitor:
    def __init__(self):
        self.samples = []
        self.done = threading.Event()
        self.fd = None
        self.created = None
        self.start = time.monotonic()
        try:
            fd = int(os.environ.pop(FD_ENV))
            st = os.fstat(fd)
            if fd > 2 and stat.S_ISREG(st.st_mode) and not st.st_nlink and st.st_uid == os.getuid():
                self.fd = fd
        except (KeyError, ValueError, OSError):
            pass

    def watch(self, docker, record, check):
        self.created = time.monotonic()
        if self.fd is None:
            return
        def sample():
            try:
                state = check(docker, record)
                if state.get('id') != record['id']:
                    return
                uri = '/containers/'+record['id']+'/stats?stream=false&one-shot=true'
                while not self.done.wait(1):
                    _, data = docker.request('GET', uri, timeout=2)
                    if data.get('id') != record['id']:
                        return
                    cpu = data.get('cpu_stats',{}).get('cpu_usage',{}).get('total_usage')
                    memory = data.get('memory_stats',{}).get('usage')
                    if not (type(cpu) is int and cpu > 0):
                        cpu = None
                    if not (type(memory) is int and memory > 0):
                        memory = None
                    if cpu or memory:
                        self.samples.append([time.monotonic(),cpu,memory])
                        if len(self.samples)>4096:
                            # Bound the series, retaining its peak memory and latest CPU.
                            self.samples = [max(self.samples,key=lambda row:row[2] or 0),self.samples[-1]]
            except Exception:
                return
        try:
            threading.Thread(target=sample, daemon=True).start()
        except RuntimeError:
            pass

    def finish(self):
        self.done.set()
        try:
            if self.fd is not None and self.created is not None:
                os.write(self.fd,json.dumps(dict(samples=list(self.samples),
                    create=self.created-self.start,attach=time.monotonic()-self.created)).encode())
        except Exception:
            pass


def summary(records):
    """A sampled lower bound, never a sum of non-concurrent individual peaks."""
    cpu, mem, buckets = [], [], {}
    for record in records:
        times = [row[1] for row in record['samples'] if row[1]]
        if times:
            cpu.append(max(times))
        by_second = {}
        for timestamp, _, value in record['samples']:
            if value:
                mem.append(value)
                by_second[int(timestamp)] = value
        for second,value in by_second.items():
            buckets[second] = buckets.get(second,0) + value
    return dict(docker_cpu_seconds=sum(cpu)/1e9 if cpu else None,
        docker_peak_memory_bytes=max(mem,default=None),
        docker_sampled_aggregate_peak_bytes=max(buckets.values(),default=None),
        docker_timed_jobs=len(records), docker_cpu_observed_jobs=len(cpu),
        docker_create_seconds=sum(r['create'] for r in records) if records else None,
        docker_attached_seconds=sum(r['attach'] for r in records) if records else None,
        docker_scope='Own guarded jobs only, excluding probe. Docker stats sampled about once per second. '
            'CPU sums last available cumulative counters. Memory is maximum usage per container and '
            'maximum of sums in one-second buckets. Short jobs or late peaks can be missed.')
