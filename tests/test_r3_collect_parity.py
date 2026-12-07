"""R3-03: the standalone-parity collector rejects hollow, self, reused and undeclared evidence.

Synthetic receipt trees in the exact shape written by
``docs/validation/remediation/direct_parity.py``; no CRISPResso execution.
"""
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'docs/validation/remediation/collect_parity.py'
spec = importlib.util.spec_from_file_location('collect_parity_r3', SCRIPT)
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree(root, runs=('run0', 'run1'), *, label='fam'):
    managed, direct = root / 'managed', root / 'direct'
    rows, expected = [], []
    for i, run_id in enumerate(runs):
        cell = managed / run_id
        cell.mkdir(parents=True)
        for name, body in (('reproduce.sh', f'script {i}'), ('info.json', f'{{"managed": {i}}}'),
                           ('r1.fq', f'R1 {i}'), ('r2.fq', f'R2 {i}')):
            (cell / name).write_text(body)
        rows.append(dict(id=run_id, execution_status='COMPLETED', mode='native_prime_editing',
                         population='all_prepared_pairs', input_pairs=100, runtime_identity_status='VERIFIED',
                         runtime_receipt={'image_id': 'sha256:img'}, physical_mate_order=['R1', 'R2'],
                         paths={k: f'{run_id}/{v}' for k, v in (('script', 'reproduce.sh'), ('info', 'info.json'),
                                                                  ('r1', 'r1.fq'), ('r2', 'r2.fq'))},
                         sha256={k: sha(cell / v) for k, v in (('script', 'reproduce.sh'), ('info', 'info.json'),
                                                                 ('r1', 'r1.fq'), ('r2', 'r2.fq'))}))
    (managed / 'native_runs.json').write_text(json.dumps(dict(sample_id='S1', target_name='T1', runs=rows)))
    for row in rows:
        out = direct / f'{row["id"]}-manual'
        (out / 'replay/output/CRISPResso_on_x').mkdir(parents=True)
        info = out / 'replay/output/CRISPResso_on_x/CRISPResso2_info.json'
        # Distinct executions produce distinct info files even when every integer is equal.
        info.write_text(json.dumps(dict(direct_execution=row['id'], started='distinct timestamp ' + row['id'])))
        receipt = dict(id=row['id'], sample='S1', target='T1', population='all_prepared_pairs', input_pairs=100,
                       input_sha256=[row['sha256']['r1'], row['sha256']['r2']], script_sha256=row['sha256']['script'],
                       managed_info_sha256=row['sha256']['info'], direct_info_sha256=sha(info), image='sha256:img',
                       status='PASS', integers=[dict(metric='aligned', managed=90, direct=90, difference=0),
                                                dict(metric='prime_edited', managed=30, direct=30, difference=0)],
                       allele_identities=4, allele_abundance=90, alleles_equal=True,
                       reference_order_sequences_and_windows_equal=True, effective_arguments_equal=True)
        (out / 'parity.json').write_text(json.dumps(receipt))
        expected.append(dict(receipt=f'{row["id"]}-manual', run_id=row['id'], managed_info_sha256=row['sha256']['info']))
    return managed, direct, {label: expected}


def receipt(direct, run_id):
    return direct / f'{run_id}-manual' / 'parity.json'


def edit(direct, run_id, **changes):
    path = receipt(direct, run_id)
    data = json.loads(path.read_text()); data.update(changes); path.write_text(json.dumps(data))


def collect(managed, direct, expected, label='fam'):
    return cp.collect([(label, str(managed), str(direct))], expected)


def test_distinct_executions_with_identical_integers_are_accepted(tmp_path):
    managed, direct, expected = tree(tmp_path)
    summary, locations, table = collect(managed, direct, expected)
    assert [s['native_run'] for s in summary] == ['run0', 'run1']
    assert all(s['status'] == 'PASS' and s['integer_fields'] == 2 for s in summary)
    assert [row[2:5] for row in table] == [(90, 90, 0), (30, 30, 0)] * 2
    assert summary[0]['direct_info_sha256'] != summary[1]['direct_info_sha256']


def test_honest_failure_is_published_as_failure(tmp_path):
    managed, direct, expected = tree(tmp_path)
    edit(direct, 'run0', status='FAIL', integers=[dict(metric='aligned', managed=90, direct=91, difference=1)])
    summary, _, _ = collect(managed, direct, expected)
    assert [s['status'] for s in summary] == ['FAIL', 'PASS']


def zero_fields(managed, direct):
    edit(direct, 'run0', integers=[])
def self_comparison(managed, direct):
    edit(direct, 'run0', direct_info_sha256=json.loads(receipt(direct, 'run0').read_text())['managed_info_sha256'])
def reused_output(managed, direct):
    shutil.copyfile(direct / 'run0-manual/replay/output/CRISPResso_on_x/CRISPResso2_info.json',
                    direct / 'run1-manual/replay/output/CRISPResso_on_x/CRISPResso2_info.json')
    edit(direct, 'run1', direct_info_sha256=json.loads(receipt(direct, 'run0').read_text())['direct_info_sha256'])
def unretained_output(managed, direct):
    (direct / 'run0-manual/replay/output/CRISPResso_on_x/CRISPResso2_info.json').unlink()
def changed_output(managed, direct):
    (direct / 'run0-manual/replay/output/CRISPResso_on_x/CRISPResso2_info.json').write_text('{}')
def duplicate_receipt(managed, direct):
    shutil.copytree(direct / 'run0-manual', direct / 'run0-copy')
def missing_receipt(managed, direct):
    shutil.rmtree(direct / 'run1-manual')
def unrelated_receipt(managed, direct):
    (direct / 'zz').mkdir()
    data = json.loads(receipt(direct, 'run0').read_text()); data['managed_info_sha256'] = 'f' * 64
    (direct / 'zz/parity.json').write_text(json.dumps(data))
def swapped_locations(managed, direct):
    a, b = receipt(direct, 'run0'), receipt(direct, 'run1')
    text = a.read_text(); a.write_text(b.read_text()); b.write_text(text)
def identity_sample(managed, direct):
    edit(direct, 'run0', sample='S2')
def identity_pairs(managed, direct):
    edit(direct, 'run0', input_pairs=99)
def wrong_difference(managed, direct):
    edit(direct, 'run0', integers=[dict(metric='aligned', managed=90, direct=91, difference=0)], status='FAIL')
def boolean_count(managed, direct):
    edit(direct, 'run0', integers=[dict(metric='aligned', managed=True, direct=True, difference=0)])
def contradictory(managed, direct):
    edit(direct, 'run0', integers=[dict(metric='aligned', managed=90, direct=91, difference=1)])
def repeated_field(managed, direct):
    edit(direct, 'run0', integers=[dict(metric='aligned', managed=1, direct=1, difference=0)] * 2)
def tampered_managed(managed, direct):
    (managed / 'run0/info.json').write_text('changed')


@pytest.mark.parametrize('attack,message', [
    (zero_fields, 'compares no native integers'),
    (self_comparison, 'Self-comparison'),
    (reused_output, 'Reused standalone output'),
    (unretained_output, 'exactly one retained standalone output'),
    (changed_output, 'exactly one retained standalone output'),
    (duplicate_receipt, 'Duplicate direct parity receipt|not the declared location'),
    (missing_receipt, 'Missing direct parity receipts'),
    (unrelated_receipt, 'Unbound direct parity receipt'),
    (swapped_locations, 'not the declared location'),
    (identity_sample, 'identity differs'),
    (identity_pairs, 'identity differs'),
    (wrong_difference, 'difference does not match'),
    (boolean_count, 'Malformed integer comparison'),
    (contradictory, 'Contradictory receipt'),
    (repeated_field, 'Repeated integer field'),
    (tampered_managed, 'Changed run sources'),
])
def test_adversarial_receipts_are_rejected(tmp_path, attack, message):
    managed, direct, expected = tree(tmp_path)
    attack(managed, direct)
    with pytest.raises(ValueError, match=message):
        collect(managed, direct, expected)


def test_undeclared_and_unknown_expected_executions(tmp_path):
    managed, direct, expected = tree(tmp_path)
    # A completed managed run that the inventory does not declare cannot be published.
    with pytest.raises(ValueError, match='outside the expected inventory'):
        collect(managed, direct, {'fam': expected['fam'][:1]})
    ghost = dict(receipt='ghost-manual', run_id='ghost', managed_info_sha256='e' * 64)
    with pytest.raises(ValueError, match='not completed managed runs'):
        collect(managed, direct, {'fam': expected['fam'] + [ghost]})
    with pytest.raises(ValueError, match='differ from the expected inventory'):
        cp.collect([('other', str(managed), str(direct))], expected)


def test_duplicate_labels_and_undeclared_duplicates(tmp_path):
    managed, direct, expected = tree(tmp_path / 'a')
    with pytest.raises(ValueError, match='Duplicate case label'):
        cp.collect([('fam', str(managed), str(direct))] * 2, None)
    duplicate_receipt(managed, direct)
    # Historical (undeclared-location) callers still reject an exact duplicate receipt.
    with pytest.raises(ValueError, match='Duplicate direct parity receipt'):
        list(cp.records('fam', managed, direct))


def test_expected_inventory_contract(tmp_path):
    path = tmp_path / 'expected.json'
    path.write_text(json.dumps(dict(contract='parity-expected-v1', cases={'fam': []})))
    with pytest.raises(ValueError, match='declares no executions'):
        cp.load_expected(path)
    entry = dict(receipt='../x', run_id='r', managed_info_sha256='a' * 64)
    path.write_text(json.dumps(dict(contract='parity-expected-v1', cases={'fam': [entry]})))
    with pytest.raises(ValueError, match='Invalid or duplicate'):
        cp.load_expected(path)
    path.write_text(json.dumps(dict(cases={})))
    with pytest.raises(ValueError, match='contract'):
        cp.load_expected(path)


def write_expected(path, *inventories):
    cases = {}
    for inventory in inventories:
        cases.update(inventory)
    path.write_text(json.dumps(dict(contract='parity-expected-v1', cases=cases)))
    return path


def test_cli_publishes_transactionally(tmp_path):
    managed, direct, expected = tree(tmp_path / 'good', label='good')
    inventory = write_expected(tmp_path / 'expected.json', expected)
    out, local = tmp_path / 'pub/parity', tmp_path / 'local.json'
    assert cp.main(['--case', 'good', str(managed), str(direct), '--expected-inventory', str(inventory),
                    '--output', str(out), '--local-paths', str(local)]) == 0
    assert sorted(p.name for p in out.iterdir()) == ['direct-parity.html', 'direct-parity.xlsx',
                                                     'integer-parity.tsv', 'native-parity.json']
    assert (out / 'integer-parity.tsv').read_text().count('\n') == 1 + 4
    assert len(json.loads(local.read_text())) == 2
    assert not list(out.parent.glob('.parity.incomplete-*')) and not list(out.parent.glob('*.failed-attempt-*'))
    # Never overwrites an existing publication.
    assert cp.main(['--case', 'good', str(managed), str(direct), '--expected-inventory', str(inventory),
                    '--output', str(out), '--local-paths', str(tmp_path / 'local2.json')]) == 1


def test_cli_failure_leaves_no_partial_publication(tmp_path, capsys):
    good_m, good_d, good = tree(tmp_path / 'good', label='good')
    bad_m, bad_d, bad = tree(tmp_path / 'bad', label='bad')
    shutil.rmtree(bad_d / 'run1-manual')
    inventory = write_expected(tmp_path / 'expected.json', good, bad)
    out, local = tmp_path / 'pub/parity', tmp_path / 'local.json'
    code = cp.main(['--case', 'good', str(good_m), str(good_d), '--case', 'bad', str(bad_m), str(bad_d),
                    '--expected-inventory', str(inventory), '--output', str(out), '--local-paths', str(local)])
    assert code == 1
    assert not out.exists() and not local.exists()
    assert not list(out.parent.glob('.parity.incomplete-*'))
    failures = list(out.parent.glob('parity.failed-attempt-*.json'))
    assert len(failures) == 1
    report = json.loads(failures[0].read_text())
    assert report['published'] is False and 'Missing direct parity receipts' in report['error']
    assert 'nothing published' in capsys.readouterr().err


def test_declared_execution_that_failed_in_the_managed_workspace_is_rejected(tmp_path):
    managed, direct, expected = tree(tmp_path)
    doc = json.loads((managed / 'native_runs.json').read_text())
    doc['runs'][1]['execution_status'] = 'FAILED'
    (managed / 'native_runs.json').write_text(json.dumps(doc))
    shutil.rmtree(direct / 'run1-manual')
    # Without a declared inventory the failed run silently drops out (historical API) ...
    assert [s['native_run'] for s, _, _ in cp.records('fam', managed, direct)] == ['run0']
    # ... with it, the publication is refused.
    with pytest.raises(ValueError, match='not completed managed runs'):
        collect(managed, direct, expected)
