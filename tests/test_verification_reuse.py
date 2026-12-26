"""Record reuse must never replace content verification or cross an audit boundary."""
import gzip
import json
import os

import pytest

from peanalyzer import analysis_verify as av, demux_verify as dv, workflow
from peanalyzer.performance import Invocation, fresh_record_checks
from test_demux_verify import completed
from test_m31 import prepared
from test_m7 import case


def test_reuse_scope_and_independent_final_pass(prepared, monkeypatch):
    original = av.paired_fastq
    calls = []

    def counted(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(av, 'paired_fastq', counted)
    run = Invocation(2, True)
    try:
        first = av.verify_analysis_output(prepared)
        parsed = len(calls)
        assert parsed > 0
        first.manifest['samples'].clear()
        assert av.verify_analysis_output(prepared).manifest['samples']
        assert len(calls) == parsed
        with fresh_record_checks():
            av.verify_analysis_output(prepared)
            av.verify_analysis_output(prepared)
            assert len(calls) == 2 * parsed
    finally:
        stats = run.finish()['record_verification']
    assert stats['analysis_calls'] == 4 and stats['analysis_cumulative_seconds'] > 0
    assert stats['prepared_reused'] > 0 and stats['demux_reused'] > 0
    # Standalone calls have no cache, even for byte-identical empty samples.
    separate = av.verify_analysis_output(prepared)
    assert len(calls) == 2 * parsed + 2 * len(separate.manifest["samples"])


@pytest.mark.parametrize('source', [True, False])
def test_warm_check_rehashes_same_size_and_mtime(prepared, completed, source):
    with fresh_record_checks():
        first = av.verify_analysis_output(prepared)
        path = (completed/'02_demultiplexed_fastq/1B_R1.fastq.gz' if source else
                prepared/first.manifest['samples']['1B']['files']['r1']['path'])
        info = path.stat()
        data = bytearray(path.read_bytes())
        data[4] ^= 1  # Only the gzip timestamp changes. Decoded records are identical.
        path.write_bytes(data)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        with pytest.raises(av.AnalysisVerificationError, match='hash'):
            av.verify_analysis_output(prepared)


def test_refreshed_hash_cannot_reuse_comparison(prepared):
    with fresh_record_checks():
        manifest = av.verify_analysis_output(prepared).manifest
        file = manifest['samples']['1B']['files']['r1']
        path = prepared/file['path']
        lines = gzip.decompress(path.read_bytes()).splitlines(keepends=True)
        lines[2] = b'+different\n'
        path.write_bytes(gzip.compress(b''.join(lines)))
        file.update(size_bytes=path.stat().st_size, sha256=dv.sha256_file(path))
        (prepared/'analysis_manifest.json').write_text(json.dumps(manifest))
        for _ in range(2):
            with pytest.raises(av.AnalysisVerificationError, match='differs'):
                av.verify_analysis_output(prepared)


def test_file_changed_between_hash_and_parse_is_not_cached(completed, monkeypatch):
    original = dv.paired_fastq
    def replace_once(first, second, **kwargs):
        monkeypatch.setattr(dv, 'paired_fastq', original)
        compressed = bytearray(first.read_bytes())
        compressed[4] ^= 1
        first.write_bytes(compressed)
        return original(first, second, **kwargs)

    with fresh_record_checks():
        monkeypatch.setattr(dv, 'paired_fastq', replace_once)
        with pytest.raises(dv.DemuxVerificationError, match='changed during record verification'):
            dv.verify_demux_output(completed)


def test_no_cache_and_invalid_resume_preserve_completion(case):
    options, _ = case
    root = options['output']
    workflow.execute_workflow(**options, policy={}, cache=False)
    stats = json.loads((root/'performance.json').read_text())['record_verification']
    assert stats['prepared_parsed'] > 0 and stats['demux_parsed'] > 0
    assert stats['prepared_reused'] == stats['demux_reused'] == 0
    before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
    with pytest.raises(ValueError, match='Workers'):
        workflow.resume_workflow(**options, policy={}, workers=3, force=['metrics'])
    assert before == {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
