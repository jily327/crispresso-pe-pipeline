"""SCI-05-class probe: does a target-level native fraction stay REPORTABLE in exports when M4 BLOCKS it?

Uses the repository's genuine historical comparator CRISPResso outputs (test_m4 archive fixture) and
the existing 'diagnostic_window' / anchor-difference attacks, then the PRODUCTION write_native_runs +
measurement export (make_document) on a metrics cell assembled from those comparator runs.
"""
import json, os, shutil, sys
from pathlib import Path

import pytest

sys.path.insert(0, os.environ['PEA_TESTS'])
from test_m4 import archive, collect, mutate_info, panel   # noqa: E402,F401  (archive is a fixture)
from peanalyzer.backend.native_runs import write_native_runs   # noqa: E402
from peanalyzer.measurement_exports import make_document       # noqa: E402


def cell_from(root, result, tmp_path):
    cell = tmp_path / 'cell'
    cell.mkdir()
    shutil.copytree(root / 'comparator', cell / 'comparator')
    (cell / 'result.json').write_text(result.model_dump_json(indent=2))
    sample = json.loads((root / 'analysis/analysis_manifest.json').read_text())['samples']['1B']
    inv = write_native_runs(cell, '1B', result.target_id, panel(), sample)
    return cell, inv


@pytest.mark.parametrize('attack', ['none', 'diagnostic_window'])
def test_native_fraction_eligibility_vs_m4(archive, tmp_path, attack):
    root = tmp_path / 'run'; shutil.copytree(archive, root)
    if attack == 'diagnostic_window':
        mutate_info(root, lambda d: d['results']['refs']['Reference'].update(include_idxs=[40]))
    result = collect(root)
    m4 = result.target_metrics.target_crispresso_native_pe
    cell, inv = cell_from(root, result, tmp_path)
    doc = make_document(cell, result)
    rows = [r for r in doc['rows'] if r['measurement'] == 'Prime-edited reference fraction']
    print(f'\n[{attack}] M4 target_crispresso_native_pe: {m4.status} {m4.numerator}/{m4.denominator} {m4.reason_codes}')
    for run in inv['runs']:
        print(f'  native run {run["id"]}: {run["execution_status"]}/{run["extraction_status"]} runtime={run["runtime_identity_status"]}')
    for r in rows:
        print(f'  EXPORT {r["measurement_source"]} | {r["native_execution_id"]} {r["population"]}: '
              f'{r["numerator"]}/{r["denominator"]} eligibility={r["eligibility"]} reasons={r["reasons"]}')
    assert rows, 'no native PE fraction rows emitted'


from test_m4 import test_empirical_anchor_difference_from_independently_reconciled_tables as _anchor_test  # noqa: E402
import inspect, textwrap   # noqa: E402
from peanalyzer.backend.native_runs import CORE, verify_native_runs   # noqa: E402
from peanalyzer.docker_runtime import IMAGE   # noqa: E402


def add_receipts(root):
    """Write the receipt line the pinned Docker wrapper emits for every genuine production run."""
    for ex in (root / 'comparator').glob('*/execution.json'):
        argv = json.loads(ex.read_text())['argv']
        line = 'PEAnalyzer pinned Docker receipt ' + json.dumps(dict(image=IMAGE, argv=argv[1:], core=CORE)) + '\n'
        with (ex.parent / 'stderr.txt').open('a') as h:
            h.write(line)


def apply_anchor_difference(root):
    """Same consistent one-read anchor change as the developer's own M4 test (all tables stay reconciled)."""
    import csv, io, zipfile
    child = root / 'comparator/copy2/output/CRISPResso_on_unrouted'
    mutate_info(root, lambda d: d['results']['alignment_stats']['counts_total'].update({'Reference': 74, 'Prime-edited': 31}))
    path = child / 'CRISPResso_quantification_of_editing_frequency.txt'
    lines = path.read_text().splitlines(); header = lines[0].split('\t'); idx = header.index('Reads_aligned')
    for i in (1, 2):
        row = lines[i].split('\t'); row[idx] = str(74 if row[0] == 'Reference' else 31); lines[i] = '\t'.join(row)
    path.write_text('\n'.join(lines) + '\n')
    running = json.loads((child / 'CRISPResso2_info.json').read_text())['running_info']
    archive_path = child / running['allele_frequency_table_zip_filename']
    with zipfile.ZipFile(archive_path) as z:
        rows = list(csv.DictReader(io.StringIO(z.read(running['allele_frequency_table_filename']).decode()), delimiter='\t'))
    for name, delta in [('Reference', -1), ('Prime-edited', 1)]:
        row = next(r for r in rows if r['Reference_Name'] == name and int(r['#Reads']) > 1)
        row['#Reads'] = str(int(row['#Reads']) + delta)
    buffer = io.StringIO(); writer = csv.DictWriter(buffer, fieldnames=rows[0].keys(), delimiter='\t', lineterminator='\n')
    writer.writeheader(); writer.writerows(rows)
    with zipfile.ZipFile(archive_path, 'w') as z:
        z.writestr(running['allele_frequency_table_filename'], buffer.getvalue())


@pytest.mark.parametrize('attack', ['none', 'anchor_difference'])
def test_native_fraction_with_verified_runtime(archive, tmp_path, attack):
    root = tmp_path / 'run'; shutil.copytree(archive, root)
    if attack == 'anchor_difference':
        apply_anchor_difference(root)
    add_receipts(root)
    result = collect(root)
    m4 = result.target_metrics.target_crispresso_native_pe
    cell, inv = cell_from(root, result, tmp_path)
    sample = json.loads((root / 'analysis/analysis_manifest.json').read_text())['samples']['1B']
    verify_native_runs(cell, '1B', result.target_id, panel(), sample)   # the publication gate accepts this cell
    doc = make_document(cell, result)
    rows = [r for r in doc['rows'] if r['measurement'] == 'Prime-edited reference fraction']
    print(f'\n[verified-runtime/{attack}] M4 target_crispresso_native_pe: {m4.status} {m4.numerator}/{m4.denominator} {m4.reason_codes}')
    for run in inv['runs']:
        print(f'  native run {run["id"]}: {run["execution_status"]}/{run["extraction_status"]} runtime={run["runtime_identity_status"]}')
    for r in rows:
        print(f'  EXPORT {r["native_execution_id"]} {r["population"]}: {r["numerator"]}/{r["denominator"]} '
              f'eligibility={r["eligibility"]} reasons={r["reasons"]}')
    if attack == 'anchor_difference':
        assert m4.status == 'BLOCKED' and 'ANCHOR_DEPENDENT_NATIVE_RESULT' in m4.reason_codes


def test_native_fraction_diagnostic_window_ndarray(archive, tmp_path):
    """Window containing a copy-diagnostic site, in genuine CRISPResso ndarray encoding, verified runtime."""
    root = tmp_path / 'run'; shutil.copytree(archive, root)
    info = root / 'comparator/copy2/output/CRISPResso_on_unrouted/CRISPResso2_info.json'
    original = json.loads(info.read_text())['results']['refs']['Reference']['include_idxs']
    mutate_info(root, lambda d: d['results']['refs']['Reference'].update(
        include_idxs={'_type': 'np.ndarray', 'value': sorted(set((original.get('value') if isinstance(original, dict) else original) + [40]))}))
    add_receipts(root)
    result = collect(root)
    m4 = result.target_metrics.target_crispresso_native_pe
    cell, inv = cell_from(root, result, tmp_path)
    print(f'\n[diag-window-ndarray] original include_idxs encoding: {type(original).__name__}; M4: {m4.status} {m4.reason_codes}')
    for run in inv['runs']:
        print(f'  native run {run["id"]}: {run["execution_status"]}/{run["extraction_status"]} reasons={run["reasons"][:2]}')
    sample = json.loads((root / 'analysis/analysis_manifest.json').read_text())['samples']['1B']
    try:
        verify_native_runs(cell, '1B', result.target_id, panel(), sample)
        gate = 'ACCEPTED'
    except ValueError as e:
        gate = 'REFUSED: ' + str(e)
    print('  publication native gate:', gate)
    for r in [r for r in make_document(cell, result)['rows'] if r['measurement'] == 'Prime-edited reference fraction']:
        print(f'  EXPORT {r["native_execution_id"]}: {r["numerator"]}/{r["denominator"]} eligibility={r["eligibility"]}')


def test_n01_with_final_native_mode(archive, tmp_path):
    """N-01 re-check with the comparator execution records carrying native_reference (as final-revision runs do)."""
    root = tmp_path / 'run'; shutil.copytree(archive, root)
    info = root / 'comparator/copy2/output/CRISPResso_on_unrouted/CRISPResso2_info.json'
    original = json.loads(info.read_text())['results']['refs']['Reference']['include_idxs']
    mutate_info(root, lambda d: d['results']['refs']['Reference'].update(
        include_idxs={'_type': 'np.ndarray', 'value': sorted(set((original.get('value') if isinstance(original, dict) else original) + [40]))}))
    for ex in (root / 'comparator').glob('*/execution.json'):
        data = json.loads(ex.read_text()); data['native_reference'] = {'audit_marker': 'present as in final comparator runs'}
        ex.write_text(json.dumps(data))
    add_receipts(root)
    result = collect(root)
    m4 = result.target_metrics.target_crispresso_native_pe
    cell, inv = cell_from(root, result, tmp_path)
    print(f'\n[n01-final-mode] M4: {m4.status} {m4.reason_codes}')
    for run in inv['runs']:
        print(f'  native run {run["id"]}: mode={run["mode"]} {run["execution_status"]}/{run["extraction_status"]}')
    for r in [r for r in make_document(cell, result)['rows'] if r['measurement'] == 'Prime-edited reference fraction']:
        print(f'  EXPORT {r["native_execution_id"]}: {r["numerator"]}/{r["denominator"]} eligibility={r["eligibility"]} '
              f'reasons={r["reasons"]} observation={r["observation"]}')


@pytest.mark.parametrize('target_name', ['insertion_products', 'prepared_products', 'none'])
def test_supplementary_failure_blocks_native(archive, tmp_path, monkeypatch, target_name):
    """Part B: does a failing SUPPLEMENTARY interpretation block the otherwise valid native target metric?"""
    import peanalyzer.backend.metrics as bm
    import peanalyzer.metrics.production as prod
    root = tmp_path / 'run'; shutil.copytree(archive, root)
    add_receipts(root)
    def boom(*a, **k): raise ValueError('AUDIT_SUPPLEMENTARY_FAILURE')
    if target_name == 'insertion_products': monkeypatch.setattr(bm, 'insertion_products', boom)
    if target_name == 'prepared_products': monkeypatch.setattr(prod, 'prepared_products', boom)
    result = collect(root)
    n = result.target_metrics.target_crispresso_native_pe; e = result.target_metrics.total_precise_pe
    print(f'\n[supp-fail:{target_name}] native: {n.status} {n.numerator}/{n.denominator} {n.reason_codes} | '
          f'raw-pair exact: {e.status} {e.numerator}/{e.denominator} {e.reason_codes} | anchor failures={result.anchor_evidence.get("failures")}')
