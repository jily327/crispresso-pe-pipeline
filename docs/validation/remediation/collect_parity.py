"""Publish integer comparisons from retained manual replays, binding each to its managed input manifest.

Use --case LABEL MANAGED_ROOT DIRECT_ROOT once per qualification family, with an
--expected-inventory declaring every execution that must have a receipt (R3-03).
Nothing is published unless every case validates; a failed attempt writes only a
separate ``<output>.failed-attempt-*.json`` diagnostic.
The source workspaces and private laboratory FASTQs stay local.
"""
import argparse
import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path


def sha(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle,'sha256').hexdigest()


EXPECTED_CONTRACT = 'parity-expected-v1'
RECEIPT_IDENTITY = ('sample', 'target', 'population', 'input_pairs')


def is_count(value):
    return type(value) is int and value >= 0


def load_expected(path):
    """Explicit inventory: {"contract": ..., "cases": {LABEL: [{"receipt", "run_id", "managed_info_sha256"}]}}."""
    data = json.loads(Path(path).read_text())
    if data.get('contract') != EXPECTED_CONTRACT or not isinstance(data.get('cases'), dict):
        raise ValueError('Expected inventory must declare contract parity-expected-v1 and cases')
    for label, entries in data['cases'].items():
        if not isinstance(entries, list) or not entries:
            raise ValueError(f'Expected inventory declares no executions for {label}')
        receipts = [e.get('receipt') for e in entries]
        keys = [(e.get('managed_info_sha256'), e.get('run_id')) for e in entries]
        if (any(not isinstance(r, str) or not r or Path(r).is_absolute() or '..' in Path(r).parts for r in receipts)
                or len(set(receipts)) != len(receipts) or len(set(keys)) != len(keys)
                or any(not all(isinstance(v, str) and v for v in key) for key in keys)):
            raise ValueError(f'Invalid or duplicate expected execution in {label}')
    return data['cases']


def records(label, managed, direct, expected=None):
    """Yield bound parity summaries; raise ValueError for any hollow, unbound or reused evidence.

    ``expected`` is the declared inventory for this case (list of receipt/run_id/
    managed_info_sha256). Without it every completed managed run is expected and
    receipt locations are not declared (historical behaviour, kept for callers).
    """
    managed, direct = Path(managed), Path(direct)
    manifests = {}
    for p in sorted(managed.rglob('native_runs.json')):
        cell = json.loads(p.read_text())
        for run in cell['runs']:
            if run['execution_status'] == 'COMPLETED' and 'info' in run['sha256']:
                key = run['sha256']['info'], run['id']
                if key in manifests:
                    raise ValueError(f'Ambiguous managed execution {run["id"]} in {label}')
                manifests[key] = (p, run, cell)
    managed_infos = {info for info, _ in manifests}
    if expected is None:
        declared = {key: None for key in manifests}
    else:
        declared = {(e['managed_info_sha256'], e['run_id']): e['receipt'] for e in expected}
        unknown = sorted(run_id for (info, run_id) in declared if (info, run_id) not in manifests)
        if unknown:
            raise ValueError(f'Expected executions are not completed managed runs in {label}: {unknown}')
    seen_keys, direct_outputs, receipt_digests = set(), {}, set()
    for file in sorted(direct.rglob('parity.json')):
        data = json.loads(file.read_text())
        key = data.get('managed_info_sha256'), data.get('id')
        if key not in manifests:
            raise ValueError(f'Unbound direct parity receipt {file}')
        if key not in declared:
            raise ValueError(f'Receipt for an execution outside the expected inventory {file}')
        if key in seen_keys:
            raise ValueError(f'Duplicate direct parity receipt {file}')
        seen_keys.add(key)
        location = file.parent.relative_to(direct).as_posix()
        if declared[key] is not None and declared[key] != location:
            raise ValueError(f'Receipt location {location} is not the declared location of its execution ({file})')
        digest = sha(file)
        if digest in receipt_digests:
            raise ValueError(f'Reused direct parity receipt {file}')
        receipt_digests.add(digest)
        manifest,run,cell = manifests[key]
        script = manifest.parent/run['paths']['script']
        original = manifest.parent/run['paths']['info']
        if sha(script) != data['script_sha256'] or sha(original) != data['managed_info_sha256']:
            raise ValueError(f'Changed run sources for {file}')
        if ([run['sha256'][k] for k in ('r1','r2')] != data['input_sha256']
                or run['runtime_identity_status'] != 'VERIFIED'
                or data['image'] != run['runtime_receipt']['image_id']):
            raise ValueError(f'Runtime or input evidence disagrees for {file}')
        identity = dict(sample=cell.get('sample_id'), target=cell.get('target_name'),
                        population=run.get('population'), input_pairs=run.get('input_pairs'))
        if any(data.get(k) != identity[k] for k in RECEIPT_IDENTITY):
            raise ValueError(f'Receipt identity differs from the managed execution for {file}')
        # A receipt must bind an actual, distinct standalone output.
        direct_info = data.get('direct_info_sha256')
        if not isinstance(direct_info, str) or direct_info in managed_infos:
            raise ValueError(f'Self-comparison: direct output equals a managed output for {file}')
        outputs = sorted(file.parent.rglob('CRISPResso2_info.json')) if expected is not None else None
        if outputs is not None and (len(outputs) != 1 or sha(outputs[0]) != direct_info):
            raise ValueError(f'Receipt is not bound to exactly one retained standalone output for {file}')
        if direct_info in direct_outputs:
            raise ValueError(f'Reused standalone output for {file} and {direct_outputs[direct_info]}')
        direct_outputs[direct_info] = file
        integers = data.get('integers')
        if not isinstance(integers, list) or not integers:
            raise ValueError(f'Receipt compares no native integers {file}')
        if len({r.get('metric') for r in integers}) != len(integers):
            raise ValueError(f'Repeated integer field in {file}')
        for row in integers:
            values = row.get('managed'), row.get('direct')
            if all(is_count(v) for v in values):
                if row.get('difference') != values[1] - values[0]:
                    raise ValueError(f'Integer difference does not match its values in {file}')
            elif not (row.get('difference') is None and all(v is None or is_count(v) for v in values)):
                raise ValueError(f'Malformed integer comparison in {file}')
        if not (is_count(data.get('allele_identities')) and is_count(data.get('allele_abundance'))):
            raise ValueError(f'Malformed allele inventory in {file}')
        ok = (all(r['direct']==r['managed'] and r['difference']==0 for r in integers)
              and data['alleles_equal'] is True and data['reference_order_sequences_and_windows_equal'] is True
              and data['effective_arguments_equal'] is True)
        if data['status'] not in ('PASS', 'FAIL') or (data['status']=='PASS') != ok:
            raise ValueError(f'Contradictory receipt {file}')
        analysis = label+'/'+location
        summary = dict(analysis=analysis, sample=data['sample'], target=data['target'], native_run=run['id'],
                       mode=run['mode'],population=data['population'],pairs=data['input_pairs'],status=data['status'],
                       integer_fields=len(integers),allele_identities=data['allele_identities'],
                       aligned_abundance=data['allele_abundance'], input_sha256=data['input_sha256'],
                       prepared_mate_order=run.get('physical_mate_order'), manifest_sha256=sha(manifest),
                       managed_info_sha256=data['managed_info_sha256'], direct_info_sha256=data['direct_info_sha256'],
                       script_sha256=data['script_sha256'],parity_receipt_sha256=digest)
        yield summary, integers, dict(analysis=analysis,managed_cell=str(manifest.parent),
                     script=str(script), prepared_R1=str(manifest.parent/run['paths']['r1']),
                     prepared_R2=str(manifest.parent/run['paths']['r2']),direct_receipt=str(file))
    missing = sorted(run_id for (_, run_id) in (set(declared) - seen_keys))
    if missing:
        raise ValueError(f'Missing direct parity receipts for completed managed runs in {label}: {missing}')


def collect(cases, expected):
    """Validate every case completely before anything is published."""
    if expected is not None and sorted(expected) != sorted(label for label, _, _ in cases):
        raise ValueError('Supplied cases differ from the expected inventory')
    if len({label for label, _, _ in cases}) != len(cases):
        raise ValueError('Duplicate case label')
    summary, locations, table = [], [], []
    for label, managed, direct in cases:
        rows = list(records(label, Path(managed), Path(direct), None if expected is None else expected[label]))
        if not rows:
            raise ValueError('No completed standalone replays for '+label)
        for s, quant, location in rows:
            summary.append(s)
            locations.append(location)
            table.extend((s['analysis'],r['metric'],r['managed'],r['direct'],r['difference'],s['status']) for r in quant)
    infos = [s['direct_info_sha256'] for s in summary]
    if len(set(infos)) != len(infos):
        raise ValueError('Reused standalone output across cases')
    return summary, locations, table


def publish(output, summary, table):
    """Write every export into a private staging directory, then rename it into place."""
    import html
    import tempfile
    from openpyxl import Workbook
    output = Path(output)
    if output.exists() or output.is_symlink():
        raise ValueError(f'Output {output} exists; parity publication never overwrites')
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f'.{output.name}.incomplete-', dir=output.parent))
    try:
        with (stage/'integer-parity.tsv').open('w',newline='') as out:
            writer=csv.writer(out,delimiter='\t',lineterminator='\n')
            writer.writerow(['analysis','native_metric','managed','direct','difference','status'])
            writer.writerows(table)
        (stage/'native-parity.json').write_text(json.dumps(summary,indent=2)+'\n')
        # Companion exports refer to the same immutable native workspace receipts.
        # They are written outside the original workflow after standalone replay.
        summary_fields = ['analysis','sample','target','mode','population','pairs','integer_fields',
                          'allele_identities','aligned_abundance','status','managed_info_sha256','direct_info_sha256']
        wb = Workbook()
        ws = wb.active
        ws.title = 'Direct native parity'
        ws.append(summary_fields)
        for r in summary:
            ws.append([r[k] for k in summary_fields])
        sheet = wb.create_sheet('Matched native integers')
        sheet.append(['analysis','native_metric','managed','direct','difference','status'])
        for row in table:
            sheet.append(list(row))
        for tab in (ws,sheet):
            tab.freeze_panes = 'C2'
            tab.auto_filter.ref = tab.dimensions
            for col in ('A','B'):
                tab.column_dimensions[col].width = 42
        wb.save(stage/'direct-parity.xlsx')
        def cells(values, tag):
            return '<tr>'+''.join('<'+tag+'>'+html.escape(str(value))+'</'+tag+'>' for value in values)+'</tr>'
        page = ['<!doctype html><html lang="en"><meta charset="utf-8"><title>Standalone native parity</title>',
                '<h1>Standalone CRISPResso2 2.3.4 parity</h1>',
                '<p>Both runs used the same staged mate files, executable image, effective parameters and references. ',
                'Read counts in the full integer table can overlap across metrics and across executions.</p>',
                '<p><a href="integer-parity.tsv">Integer comparisons</a> · ',
                '<a href="direct-parity.xlsx">Excel workbook</a> · <a href="native-parity.json">Source identities</a></p>',
                '<table><thead>',cells(summary_fields,'th'),'</thead><tbody>']
        page.extend(cells((r[k] for k in summary_fields),'td') for r in summary)
        page.append('</tbody></table></html>')
        (stage/'direct-parity.html').write_text('\n'.join(line.rstrip() for line in page)+'\n')
        stage.rename(output)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def write_failure(output, error, cases):
    """Failed attempts never touch the publication path; diagnostics go to a separate file."""
    from datetime import datetime, timezone
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = Path(output).with_name(Path(output).name + f'.failed-attempt-{stamp}.json')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(status='FAILED_ATTEMPT', error=str(error), error_type=type(error).__name__,
                                    cases=[label for label, _, _ in cases], published=False), indent=2)+'\n')
    return path


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case',action='append',nargs=3,required=True,metavar=('LABEL','MANAGED_ROOT','DIRECT_ROOT'))
    parser.add_argument('--expected-inventory',type=Path,required=True,
                        help='parity-expected-v1 JSON declaring every execution and its receipt location per case')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--local-paths',type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        summary, locations, table = collect(args.case, load_expected(args.expected_inventory))
        if args.local_paths.exists() or args.local_paths.is_symlink():
            raise ValueError(f'Local path inventory {args.local_paths} exists; never overwritten')
        publish(args.output, summary, table)
    except (OSError, ValueError, KeyError, TypeError) as error:
        report = write_failure(args.output, error, args.case)
        print(f'Parity collection failed; nothing published. Diagnostics: {report}', file=sys.stderr)
        return 1
    temporary = args.local_paths.with_name(args.local_paths.name + '.incomplete')
    temporary.write_text(json.dumps(locations,indent=2)+'\n')
    temporary.rename(args.local_paths)
    return 0


if __name__=='__main__':
    sys.exit(main())
