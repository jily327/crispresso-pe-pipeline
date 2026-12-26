"""The optimized router must preserve the full per-read audit, including failures."""
from dataclasses import replace
import json

import pytest

from peanalyzer.geometry import geometry
from peanalyzer.performance import Invocation, routing_cache_enabled
from peanalyzer.remediation import panel, pair
from peanalyzer.routing import RoutingPolicy, _SampleAlignments, route_pair
from test_m312 import partial_cases


def test_same_sequence_never_reuses_quality_or_id():
    targets = panel()
    report = geometry(targets)
    policy = RoutingPolicy()
    cache = _SampleAlignments()
    rows = []
    for identifier, quality in [('first', 40), ('second', 5), ('third', 30)]:
        records = pair(targets[0].wt_sequence, identifier, quality=quality)
        actual = route_pair(records, targets, report, policy, _alignments=cache)
        assert actual == route_pair(records, targets, report, policy)
        assert actual['read_id'] == identifier
        rows.append(actual)
    assert cache.hits > 0 and cache.misses > 0
    assert rows[0]['category'] != rows[1]['category']
    assert rows[0]['evidence'] != rows[2]['evidence']


def test_complete_audit_equivalence_including_ambiguous_and_reversed_inputs():
    targets, cases = partial_cases()
    report = geometry(targets)
    policy = RoutingPolicy()
    cache = _SampleAlignments()
    for item in cases:
        original = item['records']
        swapped = tuple(replace(r, header=original[i].header) for i, r in enumerate(reversed(original)))
        for records in (original, swapped):
            expected = route_pair(records, targets, report, policy)
            for _ in range(2):
                row = route_pair(records, targets, report, policy, _alignments=cache)
                assert json.dumps(row, sort_keys=True) == json.dumps(expected, sort_keys=True)
                row['alignments'].clear()
    assert cache.hits > 0


def test_cap_bypass_and_eviction_do_not_truncate_paths(monkeypatch):
    cache = _SampleAlignments()
    monkeypatch.setattr(cache, 'MAX_ENTRIES', 1)
    _, n, paths = cache.lookup('AAAA', 'AA', 1)
    assert n > 1 and not tuple(paths) and not cache.entries
    _, n, paths = cache.lookup('AAAA', 'AA', 16)
    assert len(paths) == n > 1
    cache.lookup('CC', 'CC', 16)
    assert len(cache.entries) == 1
    assert cache.lookup('AAAA', 'AA', 16)[2] == paths
    assert cache.hits == 0
    other = _SampleAlignments()
    monkeypatch.setattr(other, 'MAX_COLUMNS_PER_ENTRY', 1)
    assert tuple(other.lookup('AAAA', 'AA', 16)[2]) == paths
    assert not other.entries and other.bypasses == 1


@pytest.mark.parametrize('enabled', [True, False])
def test_cache_scope(enabled):
    assert not routing_cache_enabled()
    invocation = Invocation(1, enabled)
    try:
        assert routing_cache_enabled() is enabled
    finally:
        invocation.finish()
    assert not routing_cache_enabled()
