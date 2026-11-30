# Derived from r3audit/probes/collect_parity_adversarial.py: adds sample/target/population/input_pairs so receipts are identity-consistent.
"""Adversarial cases against the revised collect_parity.py completeness contract (synthetic trees).
Usage: python -I collect_parity_adversarial.py PATH_TO_collect_parity.py WORKDIR
"""
import hashlib, json, runpy, shutil, subprocess, sys
from pathlib import Path

CP, W = Path(sys.argv[1]), Path(sys.argv[2])
mod = runpy.run_path(str(CP))
records = mod['records']
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def tree(root, n_runs=2):
    m, d = root / 'managed', root / 'direct'
    runs = []
    for i in range(n_runs):
        cell = m / f'run{i}'; cell.mkdir(parents=True)
        for f, body in (('reproduce.sh', f'script{i}'), ('info.json', f'{{"i":{i}}}'), ('r1.fq', f'A{i}'), ('r2.fq', f'C{i}')):
            (cell / f).write_text(body)
        runs.append(dict(id=f'run{i}', execution_status='COMPLETED', mode='m', runtime_identity_status='VERIFIED',
                         population='all', input_pairs=1, runtime_receipt={'image_id': 'img'}, physical_mate_order=['R1', 'R2'],
                         paths={'script': 'reproduce.sh', 'info': 'info.json', 'r1': 'r1.fq', 'r2': 'r2.fq'},
                         sha256={k: sha(cell / v) for k, v in (('script', 'reproduce.sh'), ('info', 'info.json'), ('r1', 'r1.fq'), ('r2', 'r2.fq'))}))
    (m / 'native_runs.json').write_text(json.dumps({'sample_id': 's', 'target_name': 't', 'runs': runs}))
    # native_runs paths are relative to the manifest's parent -> re-root them
    for r in runs:
        r['paths'] = {k: f'{r["id"]}/{v}' for k, v in r['paths'].items()}
    (m / 'native_runs.json').write_text(json.dumps({'sample_id': 's', 'target_name': 't', 'runs': runs}))
    for r in runs:
        rec = dict(id=r['id'], sample='s', target='t', population='all', input_pairs=1, status='PASS',
                   managed_info_sha256=r['sha256']['info'], direct_info_sha256='d' + r['sha256']['info'][1:],
                   script_sha256=r['sha256']['script'], input_sha256=[r['sha256']['r1'], r['sha256']['r2']],
                   image='img', integers=[dict(metric='x', managed=5, direct=5, difference=0)],
                   alleles_equal=True, reference_order_sequences_and_windows_equal=True, effective_arguments_equal=True,
                   allele_identities=1, allele_abundance=1)
        (d / r['id']).mkdir(parents=True); (d / r['id'] / 'parity.json').write_text(json.dumps(rec))
    return m, d


def run(name, mutate):
    root = W / name
    if root.exists(): shutil.rmtree(root)
    m, d = tree(root)
    mutate(m, d)
    try:
        out = list(records(name, m, d))
        verdict = 'ACCEPTED: ' + ', '.join(f"{s['native_run']}={s['status']}/{s['integer_fields']}int" for s, _, _ in out)
    except ValueError as e:
        verdict = 'REJECTED: ' + str(e).split(' /')[0][:90]
    print(f'{name:<32} {verdict}')


def edit(d, rid, **kw):
    p = d / rid / 'parity.json'; r = json.loads(p.read_text()); r.update(kw); p.write_text(json.dumps(r))


run('baseline', lambda m, d: None)
run('missing_receipt', lambda m, d: shutil.rmtree(d / 'run1'))
run('duplicate_receipt', lambda m, d: shutil.copytree(d / 'run0', d / 'run0_copy'))
def unrelated(m, d):
    (d / 'zz').mkdir(); r = json.loads((d / 'run0' / 'parity.json').read_text()); r['managed_info_sha256'] = 'f' * 64
    (d / 'zz' / 'parity.json').write_text(json.dumps(r))
run('unrelated_extra_receipt', unrelated)
run('swapped_receipts_between_runs', lambda m, d: (shutil.move(str(d / 'run0' / 'parity.json'), str(d / 'tmp.json')),
    shutil.move(str(d / 'run1' / 'parity.json'), str(d / 'run0' / 'parity.json')), shutil.move(str(d / 'tmp.json'), str(d / 'run1' / 'parity.json'))))
run('mismatch_claimed_PASS', lambda m, d: edit(d, 'run0', integers=[dict(metric='x', managed=5, direct=6, difference=1)]))
run('mismatch_honest_FAIL', lambda m, d: edit(d, 'run0', status='FAIL', integers=[dict(metric='x', managed=5, direct=6, difference=1)]))
run('empty_integer_list_PASS', lambda m, d: edit(d, 'run0', integers=[], allele_identities=0, allele_abundance=0))
run('direct_equals_managed_hash', lambda m, d: edit(d, 'run0', direct_info_sha256=json.loads((d / 'run0' / 'parity.json').read_text())['managed_info_sha256']))
run('direct_hash_reused_across_runs', lambda m, d: edit(d, 'run1', direct_info_sha256=json.loads((d / 'run0' / 'parity.json').read_text())['direct_info_sha256']))
def failed_managed(m, d):
    p = m / 'native_runs.json'; doc = json.loads(p.read_text()); doc['runs'][1]['execution_status'] = 'FAILED'; p.write_text(json.dumps(doc)); shutil.rmtree(d / 'run1')
run('failed_managed_run_unreplayed', failed_managed)
run('tampered_managed_info', lambda m, d: (m / 'run0' / 'info.json').write_text('changed'))

# Partial-output-on-failure: run the CLI with one good case and one case missing a receipt.
good_m, good_d = tree(W / 'cli_good'); bad_m, bad_d = tree(W / 'cli_bad'); shutil.rmtree(bad_d / 'run1')
out = W / 'cli_out'
if out.exists(): shutil.rmtree(out)
p = subprocess.run([sys.executable, '-I', str(CP), '--case', 'good', str(good_m), str(good_d), '--case', 'bad', str(bad_m), str(bad_d),
                    '--output', str(out), '--local-paths', str(W / 'cli_paths.json')], capture_output=True, text=True)
left = sorted(x.name for x in out.iterdir()) if out.exists() else []
rows = (out / 'integer-parity.tsv').read_text().count('\n') - 1 if (out / 'integer-parity.tsv').exists() else None
print(f'{"cli_failure_partial_outputs":<32} exit={p.returncode} files_left={left} integer-parity.tsv data rows={rows}')
