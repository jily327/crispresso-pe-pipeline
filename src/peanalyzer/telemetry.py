"""Best effort observation of a single verified, immutable Docker ID.

Only a guarded wrapper gets the inherited anonymous descriptor. Telemetry is
never an input to scientific validation or to permission to stop a container.
"""
import json
import os
import stat
import time

FD_ENV = 'JADE_STATS_FD'


class Monitor:
    def __init__(self):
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

    def attached(self):
        self.created = time.monotonic()

    def finish(self, control):
        if self.fd is None or self.created is None:
            return
        record=dict(samples=[],create=self.created-self.start,attach=time.monotonic()-self.created)
        try:
            with (control/'usage.json').open('rb') as stream:
                data=json.loads(stream.read(524288))
            if type(data.get('samples')) is list:
                candidate=dict(record,samples=data['samples'],peak=data.get('peak'))
                summary([candidate])
                record=candidate
        except Exception:
            pass
        try:
            os.write(self.fd,json.dumps(record).encode())
        except Exception:
            pass


def summary(records):
    """A sampled lower bound, never a sum of non-concurrent individual peaks."""
    cpu, mem, buckets = [], [], {}
    for record in records:
        if type(record.get('peak')) is int and record['peak']>0:
            mem.append(record['peak'])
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
        docker_scope='Guarded jobs only, excluding version probe. Linux getrusage inside each container '
            'measures backend and reaped descendants, excluding the daemon, guard and filesystem cache. '
            'CPU is user plus system time. Peak is the largest individual process RSS. Aggregate memory '
            'is the maximum one-second sum of sampled main backend RSS, not a whole-container total.')
