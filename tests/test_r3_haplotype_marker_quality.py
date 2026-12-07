"""R3-01: full-template copy calls after 1b8f50d (quality-only copy-marker gate).

Revision 20479cf required every copy-marker motif to be present in a mate
(``marker_copy``). With 150-nt mates on a 240-bp two-copy product the markers
are split between mates, so every full-template copy call was unresolved even
though each exact template identifies its copy. 1b8f50d keeps the copy assigned
by the unique exact template and instead refuses the copy call when any base
that differs between copy markers is observed below Q30 in the mate covering
it. The two-site Q30 method is unchanged.

Measured on the same fixture (``docs/validation/remediation-r3/evidence``):
20479cf full_templates copy1/copy2/unresolved = 0/0/100; 1b8f50d = 50/50/0.
The pre-fix behaviour is recorded there, not re-executed here.
"""
import gzip

import pytest

from peanalyzer.demux_verify import VerifiedSample, sha256_file
from peanalyzer.gui.models import Source
from peanalyzer.gui.scientific_projection import site_panels
from peanalyzer.haplotypes import MARKER_LENGTH, MIN_PHRED, build_panel, measure_sample
from peanalyzer.remediation import panel as pe_panel
from peanalyzer.schemas import reverse_complement

COPY_SNPS = (20, 60, 180, 210)
SITES = (110, 120)
PER_CLASS = 25


def _substitute(sequence, positions, preferred):
    chars = list(sequence)
    for p in positions:
        chars[p] = preferred if chars[p] != preferred else ('C' if preferred != 'C' else 'T')
    return ''.join(chars)


def _copies():
    wt1 = pe_panel()[0].wt_sequence
    wt2 = _substitute(wt1, COPY_SNPS, 'A')
    double = lambda wt: _substitute(wt, SITES, 'G')  # noqa: E731
    return {'copy1': {'WT': wt1, 'PE': double(wt1)}, 'copy2': {'WT': wt2, 'PE': double(wt2)}}


def _varying(panel):
    return sorted({start + i for start, region in zip(panel.marker_starts, panel.markers)
                   for i in range(MARKER_LENGTH) if len({m[i] for m in region.values()}) > 1})


def _measure(tmp_path, *, mate_length=None, low_quality=None):
    copies = _copies()
    panel = build_panel('T1', copies, excluded_positions={c: set() for c in copies})
    # A copy-differing marker base inside the mate that carries the low quality.
    low = _varying(panel)[-1 if low_quality == 'R2' else 0]
    molecules = [(c, s, copies[c][s]) for c in ('copy1', 'copy2') for s in ('WT', 'PE') for _ in range(PER_CLASS)]
    r1_path, r2_path = tmp_path / 'R1.fq.gz', tmp_path / 'R2.fq.gz'
    bad = chr(33 + MIN_PHRED - 1)
    with gzip.open(r1_path, 'wt') as r1, gzip.open(r2_path, 'wt') as r2:
        for i, (copy, state, molecule) in enumerate(molecules):
            q1, q2 = ['I'] * len(molecule), ['I'] * len(molecule)
            if low_quality == 'R1':
                q1[low] = bad
            elif low_quality == 'R2':
                q2[len(molecule) - 1 - low] = bad
            n = mate_length or len(molecule)
            r1.write(f'@{copy}_{state}_{i}/1\n{molecule[:n]}\n+\n{"".join(q1)[:n]}\n')
            r2.write(f'@{copy}_{state}_{i}/2\n{reverse_complement(molecule)[:n]}\n+\n{"".join(q2)[:n]}\n')
    sample = VerifiedSample('S1', len(molecules), r1_path, r2_path, sha256_file(r1_path), sha256_file(r2_path))
    return panel, low, measure_sample(sample, panel, (0, 0), False)


def _counts(measured, method):
    group = measured[method]
    return ({c: dict(v['counts']) for c, v in group['copies'].items()},
            dict(group['unresolved_copy']['counts']), dict(group['combined']['counts']))


EXPECTED_COPY = {'WT': PER_CLASS, 'A_only': 0, 'B_only': 0, 'AB': PER_CLASS}
EMPTY = {'WT': 0, 'A_only': 0, 'B_only': 0, 'AB': 0}
COMBINED = {'WT': 2 * PER_CLASS, 'A_only': 0, 'B_only': 0, 'AB': 2 * PER_CLASS}


def test_fixture_markers_are_split_between_150nt_mates(tmp_path):
    panel, low, _ = _measure(tmp_path, mate_length=150)
    length = len(_copies()['copy1']['WT'])
    assert length == 240
    varying = _varying(panel)
    # The precondition of the 20479cf failure: no single 150-nt mate covers every marker.
    assert any(p >= 150 for p in varying) and any(p < length - 150 for p in varying)
    assert low == varying[0]
    assert varying[-1] >= length - 150, 'R2 must cover a copy-differing marker base'


def test_partial_overlap_mates_resolve_copies_from_exact_templates(tmp_path):
    _, _, measured = _measure(tmp_path, mate_length=150)
    copies, unresolved, combined = _counts(measured, 'full_templates')
    assert copies == {'copy1': EXPECTED_COPY, 'copy2': EXPECTED_COPY}
    assert unresolved == EMPTY
    assert combined == COMBINED
    assert measured['full_templates']['combined']['assessable'] == 4 * PER_CLASS
    assert measured['full_template_exclusions'] == 0
    # Two-site Q30 copy calls still require one mate to show every marker: unchanged.
    q30_copies, q30_unresolved, q30_combined = _counts(measured, 'two_site_q30')
    assert q30_copies == {'copy1': EMPTY, 'copy2': EMPTY}
    assert q30_unresolved == COMBINED == q30_combined


def test_full_length_mates_resolve_copies_in_both_methods(tmp_path):
    _, _, measured = _measure(tmp_path)
    for method in ('full_templates', 'two_site_q30'):
        copies, unresolved, combined = _counts(measured, method)
        assert copies == {'copy1': EXPECTED_COPY, 'copy2': EXPECTED_COPY}, method
        assert unresolved == EMPTY and combined == COMBINED, method


@pytest.mark.parametrize('mate_length', [None, 150])
@pytest.mark.parametrize('mate', ['R1', 'R2'])
def test_low_quality_marker_base_refuses_full_template_copy_call(tmp_path, mate, mate_length):
    panel, low, measured = _measure(tmp_path, mate_length=mate_length, low_quality=mate)
    covered = low < (mate_length or 240) if mate == 'R1' else low >= 240 - (mate_length or 240)
    assert covered, 'fixture must place the low-quality base inside the stated mate'
    copies, unresolved, combined = _counts(measured, 'full_templates')
    # Counting contract: states are still counted once in the combined target and
    # the copy partition still sums to it; only the copy attribution is withheld.
    assert copies == {'copy1': EMPTY, 'copy2': EMPTY}
    assert unresolved == COMBINED == combined


def test_projection_reports_copy_partition_and_unresolved_scope(tmp_path):
    _, _, measured = _measure(tmp_path, mate_length=150)
    raw = dict(sample_id='S1', target_name='T1', **measured)
    source = Source(name='intended_sites.json', artifact_id='sites', sha256='0' * 64, size_bytes='1',
                    kind='json', downloadable=True)
    panels = site_panels(raw, source, 'S1', 'T1')
    full = {p.population: p for p in panels if p.method == 'Exact full-length haplotypes'}
    assert set(full) == {'Combined target', 'Copy · copy1', 'Copy · copy2', 'Unresolved copy'}
    double = lambda p: next(m for m in p.measurements if m.name == 'Complete double edit')  # noqa: E731
    for population in ('Copy · copy1', 'Copy · copy2'):
        m = double(full[population])
        assert (int(m.numerator), int(m.denominator)) == (PER_CLASS, 2 * PER_CLASS)
    m = double(full['Combined target'])
    assert (int(m.numerator), int(m.denominator)) == (2 * PER_CLASS, 4 * PER_CLASS)
    assert double(full['Unresolved copy']).fraction is None
