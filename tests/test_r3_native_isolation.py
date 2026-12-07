"""R3-02: native CRISPResso results are isolated from supplementary computations.

Fixture: the committed historical M3.1 comparator and confident Core CRISPResso
2.3.4 outputs (``test_m4.archive``; offline rehydration, no new execution).
Baseline: target_crispresso_native_pe 30/105, total_precise_pe 20/55.

Before this change (audit R3-02, revision abbae9a) an injected failure of
``insertion_products`` returned native BLOCKED ``BACKEND_OUTPUT_MALFORMED`` and
one of ``prepared_products`` returned native BLOCKED
``PREPARED_INPUT_VERIFICATION_FAILED``: both withdrew a valid native result and
misattributed the cause. These tests pin the corrected contract.
"""
import json
import shutil
from pathlib import Path

import pytest

import peanalyzer.backend.metrics as backend_metrics
import peanalyzer.metrics.production as production
from peanalyzer.backend.native_runs import CORE, verify_native_runs, write_native_runs
from peanalyzer.docker_runtime import IMAGE
from peanalyzer.fastq import paired_fastq
from peanalyzer.measurement_exports import DERIVED, NATIVE, QC, make_document
from peanalyzer.metrics import MetricResult
from peanalyzer.observability import backend_merge_reason_counts, population_observability
from peanalyzer.schemas import Target
from test_m4 import archive, collect, mutate_info, panel  # noqa: F401  (archive is a fixture)

NATIVE_BASELINE = (30, 105)
EXACT_BASELINE = (20, 55)
COPY_NATIVE = {'copy1': (18, 42), 'copy2': (12, 28)}
COPY_EXACT = {'copy1': (12, 30), 'copy2': (8, 20)}
MISATTRIBUTED = {'PREPARED_INPUT_VERIFICATION_FAILED', 'BACKEND_OUTPUT_MALFORMED', 'MISSING_INCOMPLETE_BACKEND_METRICS',
                 'BACKEND_AMBIGUOUS_RECONCILIATION_FAILED'}


class Injected(ValueError):
    """A supplementary computation fault; ValueError is what the old handlers caught."""


class NotCalled(BaseException):
    """Escapes every ``except Exception`` isolation handler, proving the call never happened."""


def ratio(record):
    return record.numerator, record.denominator


def assert_native_intact(result):
    native = result.target_metrics.target_crispresso_native_pe
    assert native.status == 'REPORTABLE' and ratio(native) == NATIVE_BASELINE, native.reason_codes
    assert not set(result.eligibility.block_reason_codes) & MISATTRIBUTED
    assert result.anchor_evidence['comparison']['anchor_invariant']
    assert not result.anchor_evidence['failures']


def boom(*args, **kwargs):
    raise Injected('injected supplementary failure')


@pytest.fixture
def baseline(archive):
    return collect(archive)


def test_normal_path_records_no_isolation_or_profile_keys(baseline):
    # Byte compatibility of historical outputs: the new keys appear only on failure / standard.
    assert 'supplementary_failures' not in baseline.anchor_evidence
    assert 'analysis_profile' not in baseline.anchor_evidence
    assert ratio(baseline.target_metrics.target_crispresso_native_pe) == NATIVE_BASELINE
    assert ratio(baseline.target_metrics.total_precise_pe) == EXACT_BASELINE


def test_insertion_products_failure_preserves_all_native_and_exact_results(archive, monkeypatch, baseline):
    monkeypatch.setattr(backend_metrics, 'insertion_products', boom)
    result = collect(archive)
    assert_native_intact(result)
    assert result.target_metrics.target_crispresso_native_pe == baseline.target_metrics.target_crispresso_native_pe
    assert ratio(result.target_metrics.total_precise_pe) == EXACT_BASELINE
    for copy in ('copy1', 'copy2'):
        row = result.copies[copy]
        assert (row.native.status, ratio(row.native)) == ('REPORTABLE', COPY_NATIVE[copy])
        assert (row.precise.status, ratio(row.precise)) == ('REPORTABLE', COPY_EXACT[copy])
    failures = result.anchor_evidence['supplementary_failures']
    assert set(failures) == {f'{scope}/{copy}/insertion_products' for scope in ('anchors', 'copies')
                             for copy in ('copy1', 'copy2')}
    assert {f['reason_code'] for f in failures.values()} == {'ALLELE_INSERTION_INTERPRETATION_FAILED'}
    assert {f['error_type'] for f in failures.values()} == {'Injected'}
    assert all('insertion_products' not in m for m in result.anchor_evidence['backend_metrics'].values())


def test_prepared_products_failure_withholds_only_raw_pair_measurement(archive, monkeypatch, baseline):
    monkeypatch.setattr(production, 'prepared_products', boom)
    result = collect(archive)
    assert_native_intact(result)
    assert result.target_metrics.target_crispresso_native_pe == baseline.target_metrics.target_crispresso_native_pe
    exact = result.target_metrics.total_precise_pe
    assert exact.status == 'BLOCKED' and ratio(exact) == (None, None)
    assert exact.reason_codes == ['RAW_PAIR_CLASSIFICATION_FAILED'] and exact.products is None
    assert result.product_evidence['target'].blocking_reasons == ['RAW_PAIR_CLASSIFICATION_FAILED']
    # Raw-pair failure is not an input-verification failure: routing and copies still run.
    for copy in ('copy1', 'copy2'):
        assert ratio(result.copies[copy].native) == COPY_NATIVE[copy]
        assert ratio(result.copies[copy].precise) == COPY_EXACT[copy]
    failure = result.anchor_evidence['supplementary_failures']['prepared_products']
    assert failure['reason_code'] == 'RAW_PAIR_CLASSIFICATION_FAILED' and failure['error_type'] == 'Injected'
    assert result.qc.exact_assessable_reads is None and result.qc.prepared_input_reads == 125


def test_prepared_count_mismatch_is_attributed_to_raw_pair_classification(archive, monkeypatch):
    original = production.prepared_products
    def short(paths, targets):
        products = original(paths, targets)
        return products.model_copy(update=dict(classification_input_reads=products.classification_input_reads - 1))
    monkeypatch.setattr(production, 'prepared_products', short)
    result = collect(archive)
    assert_native_intact(result)
    assert result.target_metrics.total_precise_pe.reason_codes == ['RAW_PAIR_CLASSIFICATION_FAILED']
    assert 'count mismatch' in result.anchor_evidence['supplementary_failures']['prepared_products']['detail']


def test_observability_failure_keeps_native_merge_gate(archive, monkeypatch, baseline):
    monkeypatch.setattr(production, 'population_observability', boom)
    result = collect(archive)
    assert_native_intact(result)
    target = result.anchor_evidence['observability']['target']
    assert target['status'] == 'SUPPLEMENTARY_FAILED'
    assert target['backend_reason_counts'] == baseline.anchor_evidence['observability']['target']['backend_reason_counts']
    assert result.target_metrics.total_precise_pe.reason_codes == ['OBSERVABILITY_ANALYSIS_FAILED']
    for copy in ('copy1', 'copy2'):
        row = result.copies[copy]
        assert (row.native.status, ratio(row.native)) == ('REPORTABLE', COPY_NATIVE[copy])
        assert row.precise.status == 'BLOCKED' and row.precise.reason_codes == ['OBSERVABILITY_ANALYSIS_FAILED']
    assert set(result.anchor_evidence['supplementary_failures']) == {
        'population_observability', 'copies/copy1/population_observability', 'copies/copy2/population_observability'}


def test_aligned_products_failure_withholds_only_copy_exact(archive, monkeypatch):
    monkeypatch.setattr(production, 'aligned_products', boom)
    result = collect(archive)
    assert_native_intact(result)
    assert ratio(result.target_metrics.total_precise_pe) == EXACT_BASELINE
    for copy in ('copy1', 'copy2'):
        row = result.copies[copy]
        assert (row.native.status, ratio(row.native)) == ('REPORTABLE', COPY_NATIVE[copy])
        assert row.precise.reason_codes == ['ALIGNED_PRODUCT_INTERPRETATION_FAILED'] and row.precise.numerator is None
        assert result.product_evidence[copy].blocking_reasons == ['ALIGNED_PRODUCT_INTERPRETATION_FAILED']
    keys = set(result.anchor_evidence['supplementary_failures'])
    assert keys == {f'{scope}/{copy}/aligned_products' for scope in ('anchors', 'copies') for copy in ('copy1', 'copy2')}


def test_product_reconciliation_mismatch_is_reported_without_discarding_native(archive, monkeypatch):
    original = production.aligned_products
    def shifted(child, native):
        products = original(child, native)
        return products.model_copy(update=dict(exact_pe=products.exact_pe + 1))
    monkeypatch.setattr(production, 'aligned_products', shifted)
    result = collect(archive)
    assert_native_intact(result)
    for copy in ('copy1', 'copy2'):
        row = result.copies[copy]
        assert ratio(row.native) == COPY_NATIVE[copy]
        assert row.precise.reason_codes == ['BACKEND_PRODUCT_RECONCILIATION_FAILED']
    rec = result.anchor_evidence['supplementary_failures']['copies/copy1/aligned_product_reconciliation']
    assert rec['products']['exact_pe'] == rec['native']['exact_numerator'] + 1


def test_evidence_failures_are_recorded(archive, monkeypatch):
    monkeypatch.setattr(production, 'prepared_evidence', boom)
    monkeypatch.setattr(production, 'aligned_evidence', boom)
    result = collect(archive)
    assert_native_intact(result)
    assert ratio(result.target_metrics.total_precise_pe) == EXACT_BASELINE
    assert result.product_evidence['target'].blocking_reasons == ['RAW_PAIR_PRODUCT_EVIDENCE_FAILED']
    assert {k: v['reason_code'] for k, v in result.anchor_evidence['supplementary_failures'].items()} == {
        'prepared_evidence': 'RAW_PAIR_PRODUCT_EVIDENCE_FAILED',
        'copies/copy1/aligned_evidence': 'ALIGNED_PRODUCT_EVIDENCE_FAILED',
        'copies/copy2/aligned_evidence': 'ALIGNED_PRODUCT_EVIDENCE_FAILED'}


def test_genuine_input_failure_still_blocks_native(archive, tmp_path):
    # Isolation must not convert a real prepared-input defect into a supplementary note.
    root = tmp_path / 'run'; shutil.copytree(archive, root)
    manifest = json.loads((root / 'analysis/analysis_manifest.json').read_text())
    path = root / 'analysis' / manifest['samples']['1B']['files']['r1']['path']
    path.write_bytes(path.read_bytes()[:-10])
    result = collect(root)
    native = result.target_metrics.target_crispresso_native_pe
    assert native.status == 'BLOCKED' and 'PREPARED_INPUT_VERIFICATION_FAILED' in native.reason_codes
    assert 'supplementary_failures' not in result.anchor_evidence


def add_receipts(root):
    for execution in (root / 'comparator').glob('*/execution.json'):
        argv = json.loads(execution.read_text())['argv']
        line = 'PEAnalyzer pinned Docker receipt ' + json.dumps(dict(image=IMAGE, argv=argv[1:], core=CORE)) + '\n'
        with (execution.parent / 'stderr.txt').open('a') as handle:
            handle.write(line)


def export_cell(root, result, tmp_path):
    cell = tmp_path / 'cell'
    cell.mkdir()
    shutil.copytree(root / 'comparator', cell / 'comparator')
    (cell / 'result.json').write_text(result.model_dump_json(indent=2))
    sample = json.loads((root / 'analysis/analysis_manifest.json').read_text())['samples']['1B']
    write_native_runs(cell, '1B', result.target_id, panel(), sample)
    verify_native_runs(cell, '1B', result.target_id, panel(), sample)
    return make_document(cell, result)


@pytest.mark.parametrize('injected', ['insertion_products', 'prepared_products'])
def test_measurement_catalog_keeps_native_counts_and_names_the_failure(archive, tmp_path, monkeypatch, injected):
    root = tmp_path / 'run'; shutil.copytree(archive, root)
    add_receipts(root)
    module = backend_metrics if injected == 'insertion_products' else production
    monkeypatch.setattr(module, injected, boom)
    result = collect(root)
    doc = export_cell(root, result, tmp_path)
    fractions = [r for r in doc['rows'] if r['measurement'] == 'Prime-edited reference fraction']
    assert fractions and all(r['measurement_source'] == NATIVE for r in fractions)
    runs = {r['id']: r for r in json.loads((tmp_path / 'cell/native_runs.json').read_text())['runs']}
    for row in fractions:
        assert row['eligibility'] == 'REPORTABLE' and row['reasons'] == []
        counts = runs[row['native_execution_id']]['counts']
        assert (row['numerator'], row['denominator']) == (counts['numerator'], counts['denominator'])
    assert {(r['numerator'], r['denominator']) for r in fractions} == {NATIVE_BASELINE}
    unavailable = [r for r in doc['rows'] if r['measurement'] == 'Supplementary measurement unavailable']
    assert unavailable and all(r['measurement_source'] == QC and r['eligibility'] == 'NOT_ASSESSABLE' for r in unavailable)
    expected = {'insertion_products': 'ALLELE_INSERTION_INTERPRETATION_FAILED',
                'prepared_products': 'RAW_PAIR_CLASSIFICATION_FAILED'}[injected]
    assert {tuple(r['reasons']) for r in unavailable} == {(expected,)}
    if injected == 'insertion_products':
        assert not [r for r in doc['rows'] if r['measurement'].startswith('Insertion product')]
    else:
        exact = next(r for r in doc['rows'] if r['measurement'] == 'total_precise_pe')
        assert exact['eligibility'] == 'BLOCKED' and exact['reasons'] == ['RAW_PAIR_CLASSIFICATION_FAILED']
        assert exact['numerator'] is None
    # The allele-derived measurement does not depend on raw-pair reconstruction.
    assert [r for r in doc['rows'] if r['measurement_source'] == DERIVED]


def test_length_only_merge_gate_equals_observability(archive, tmp_path):
    manifest = json.loads((archive / 'analysis/analysis_manifest.json').read_text())
    sample = manifest['samples']['1B']
    paths = [archive / 'analysis' / sample['files'][f'r{m}']['path'] for m in (1, 2)]
    targets = panel()
    assert backend_merge_reason_counts(paths, targets) == population_observability(paths, targets)['backend_reason_counts']
    # A population that actually triggers both merge reasons: unequal WT/PE and copy lengths.
    import gzip
    wt = targets[0].wt_sequence
    long_copy = Target.model_validate({**targets[1].model_dump(), 'wt_sequence': targets[1].wt_sequence + 'ACGTACGTAC',
                                       'prime_edited_sequence': targets[1].prime_edited_sequence + 'ACGTACGTAC'})
    pe_insert = Target.model_validate({**targets[0].model_dump(), 'prime_edited_sequence':
                                       targets[0].prime_edited_sequence[:100] + 'GGGG' + targets[0].prime_edited_sequence[100:]})
    variants = [pe_insert, long_copy]
    files = [tmp_path / 'R1.fq.gz', tmp_path / 'R2.fq.gz']
    with gzip.open(files[0], 'wt') as r1, gzip.open(files[1], 'wt') as r2:
        i = 0
        for left in range(100, 140, 3):
            for right in range(100, 140, 5):
                r1.write(f'@p{i}/1\n{wt[:left]}\n+\n{"I" * left}\n')
                r2.write(f'@p{i}/2\n{wt[::-1][:right]}\n+\n{"I" * right}\n')
                i += 1
    expected = population_observability(files, variants)['backend_reason_counts']
    assert set(expected) == {'STATE_DEPENDENT_BACKEND_MERGEABILITY', 'COPY_DEPENDENT_BACKEND_MERGEABILITY'}
    assert backend_merge_reason_counts(files, variants) == expected
    assert sum(1 for _ in paired_fastq(*files)) == i


STANDARD_FORBIDDEN = ('prepared_products', 'prepared_evidence', 'population_observability', 'aligned_products',
                      'aligned_evidence', 'verify_routing_output', 'read_extension', 'run_confident_core',
                      'run_extension')


def forbid(monkeypatch, names=STANDARD_FORBIDDEN):
    calls = []
    for name in names:
        def refuse(*args, _name=name, **kwargs):
            calls.append(_name)
            raise NotCalled(_name)
        monkeypatch.setattr(production, name, refuse)
    return calls


def test_standard_profile_call_graph_and_native_equivalence(archive, monkeypatch, baseline):
    calls = forbid(monkeypatch)
    result = collect(archive, analysis_profile='standard', routing_root=None, copy_roots=None)
    assert calls == []
    # Same native record as the advanced profile, field for field.
    assert result.target_metrics.target_crispresso_native_pe == baseline.target_metrics.target_crispresso_native_pe
    assert result.anchor_evidence['backend_metrics'] == baseline.anchor_evidence['backend_metrics']
    assert result.anchor_evidence['comparison'] == baseline.anchor_evidence['comparison']
    assert result.anchor_evidence['analysis_profile'] == 'standard'
    assert result.anchor_evidence['observability']['target'] == dict(
        status='NOT_REQUESTED',
        backend_reason_counts=baseline.anchor_evidence['observability']['target']['backend_reason_counts'])
    exact = result.target_metrics.total_precise_pe
    assert (exact.status, exact.reason_codes, exact.numerator) == ('NOT_ASSESSABLE', ['ADVANCED_ANALYSIS_NOT_REQUESTED'], None)
    for row in result.copies.values():
        for record in (row.native, row.precise):
            assert (record.status, record.reason_codes) == ('NOT_ASSESSABLE', ['ADVANCED_ANALYSIS_NOT_REQUESTED'])
    assert result.eligibility.target_metric_status == 'NOT_ASSESSABLE'
    assert result.qc.routing_assigned_reads is None and result.qc.per_copy_confident_counts == {}
    assert result.qc.target_backend_aligned_reads == 105
    assert 'supplementary_failures' not in result.anchor_evidence
    assert MetricResult.model_validate_json(result.model_dump_json()) == result


def test_standard_profile_catalog(archive, tmp_path, monkeypatch):
    root = tmp_path / 'run'; shutil.copytree(archive, root)
    add_receipts(root)
    forbid(monkeypatch)
    result = collect(root, analysis_profile='standard', routing_root=None, copy_roots=None)
    doc = export_cell(root, result, tmp_path)
    profile = [r for r in doc['rows'] if r['measurement'] == 'Analysis profile']
    assert len(profile) == 1 and profile[0]['reasons'] == ['ADVANCED_ANALYSIS_NOT_REQUESTED']
    exact = next(r for r in doc['rows'] if r['measurement'] == 'total_precise_pe')
    assert exact['eligibility'] == 'NOT_ASSESSABLE' and exact['numerator'] is None
    fractions = [r for r in doc['rows'] if r['measurement'] == 'Prime-edited reference fraction']
    assert fractions and all(r['eligibility'] == 'REPORTABLE' for r in fractions)


def test_standard_profile_rejects_supplementary_inputs(archive, tmp_path):
    from peanalyzer.metrics.production import run_metrics
    with pytest.raises(ValueError, match='standard profile'):
        run_metrics(analysis_root=archive / 'analysis', sample_id='1B', targets=panel(), analysis_id='x',
                    output=tmp_path / 'out', core=None, routing_root=archive / 'routing', analysis_profile='standard')
    with pytest.raises(ValueError, match='analysis_profile'):
        collect(archive, analysis_profile='minimal')
    assert not (tmp_path / 'out').exists()


def test_metric_status_mapping_for_not_requested():
    from peanalyzer.metrics.production import metric
    assert metric('x', 'precise', 'target_all_prepared', 'p', 10,
                  reasons=['ADVANCED_ANALYSIS_NOT_REQUESTED']).status == 'NOT_ASSESSABLE'
    # A genuine block alongside it still blocks.
    assert metric('x', 'precise', 'target_all_prepared', 'p', 10,
                  reasons=['ADVANCED_ANALYSIS_NOT_REQUESTED', 'UNQUALIFIED_BACKEND_RUNTIME']).status == 'BLOCKED'


def test_r3_04_legacy_record_native_row_follows_m4(archive, tmp_path):
    """Comparator records without native_reference (historical format) are still gated."""
    root = tmp_path / 'run'; shutil.copytree(archive, root)
    info = root / 'comparator/copy2/output/CRISPResso_on_unrouted/CRISPResso2_info.json'
    original = json.loads(info.read_text())['results']['refs']['Reference']['include_idxs']
    values = original.get('value') if isinstance(original, dict) else original
    mutate_info(root, lambda d: d['results']['refs']['Reference'].update(
        include_idxs={'_type': 'np.ndarray', 'value': sorted(set(values + [40]))}))
    for execution in (root / 'comparator').glob('*/execution.json'):
        assert 'native_reference' not in json.loads(execution.read_text())  # legacy format precondition
    add_receipts(root)
    result = collect(root)
    m4 = result.target_metrics.target_crispresso_native_pe
    assert m4.status == 'BLOCKED'
    doc = export_cell(root, result, tmp_path)
    runs = json.loads((tmp_path / 'cell/native_runs.json').read_text())['runs']
    assert {r['mode'] for r in runs} == {'conventional_wt_alignment'}  # inferred mode is legacy
    rows = [r for r in doc['rows'] if r['measurement'] == 'Prime-edited reference fraction']
    assert len(rows) == 2
    for row in rows:
        assert row['eligibility'] == 'BLOCKED' and row['fraction'] is None and row['numerator'] is None
        assert row['reasons'] == m4.reason_codes
        assert row['observation'].startswith('Raw native counts: ')


def offline_runners(archive, monkeypatch):
    """Replace backend launches by the committed archive outputs (test_m421 pattern)."""
    events = []
    def comparator(analysis, sample, targets, output, core, **kwargs):
        events.append('comparator'); shutil.copytree(archive / 'comparator', output)
        return {'anchor_failures': {}}
    def copy_core(routing, copy, output, core, **kwargs):
        events.append('copy_core:' + copy); shutil.copytree(archive / 'copies' / copy, output)
    def multi_wt(verified, sample_id, targets, core, runtime_digest, output):
        events.append('multi_wt')
    monkeypatch.setattr(production, 'run_comparator', comparator)
    monkeypatch.setattr(production, 'run_confident_core', copy_core)
    monkeypatch.setattr('peanalyzer.backend.conventional.run_conventional_panel', multi_wt)
    return events


def test_site_analysis_failure_is_isolated_in_run_metrics(archive, tmp_path, monkeypatch):
    from peanalyzer.backend.pooled import Executable
    events = offline_runners(archive, monkeypatch)
    def failing_sites(*, output, **kwargs):
        events.append('sites')
        (output / 'intended_sites.json').write_text('{"partial": true}')  # unbound partial document
        raise Injected('two-site supplementary failure')
    monkeypatch.setattr('peanalyzer.workflow_sites.write_workflow_sites', failing_sites)
    out = tmp_path / 'result'
    result = production.run_metrics(analysis_root=archive / 'analysis', sample_id='1B', targets=panel(),
                                    analysis_id='sites-failure', output=out, core=Executable('/test/core', '2.3.4', {}),
                                    routing_root=archive / 'routing')
    assert events == ['comparator', 'copy_core:copy1', 'copy_core:copy2', 'sites', 'multi_wt']
    assert_native_intact(result)
    assert ratio(result.target_metrics.total_precise_pe) == EXACT_BASELINE
    failure = result.anchor_evidence['supplementary_failures']['intended_sites']
    assert failure['reason_code'] == 'SITE_ANALYSIS_FAILED' and failure['error_type'] == 'Injected'
    assert not (out / 'intended_sites.json').exists() and 'intended_sites.json' not in result.provenance.artifacts
    assert json.loads((out / 'execution_failures.json').read_text()) == {}
    published = MetricResult.model_validate_json((out / 'result.json').read_text())
    assert published == result


def test_standard_profile_run_metrics_executes_only_native_runs(archive, tmp_path, monkeypatch):
    from peanalyzer.backend.pooled import Executable
    events = offline_runners(archive, monkeypatch)
    forbid(monkeypatch, [n for n in STANDARD_FORBIDDEN if n != 'run_confident_core'])
    monkeypatch.setattr('peanalyzer.workflow_sites.write_workflow_sites',
                        lambda **k: (_ for _ in ()).throw(NotCalled('write_workflow_sites')))
    out = tmp_path / 'result'
    result = production.run_metrics(analysis_root=archive / 'analysis', sample_id='1B', targets=panel(),
                                    analysis_id='standard', output=out, core=Executable('/test/core', '2.3.4', {}),
                                    analysis_profile='standard')
    # Native comparator anchors and the conventional multi-reference panel only.
    assert events == ['comparator', 'multi_wt']
    assert_native_intact(result)
    assert not (out / 'copies').exists() and not (out / 'extension_alleles').exists()
    assert result.anchor_evidence['analysis_profile'] == 'standard'
