"""Verify the retained negative-path artifacts against fresh, independently replayed positive runs."""
import argparse
import json
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from direct_parity import evidence, sha


def load(path):
    return json.loads(path.read_text())


def collect_retention(root, destination):
    baseline = load(Path(__file__).parent/'qualification.json')
    current = load(destination/'qualification.json')
    assert current['cases'].keys() == baseline['cases'].keys()
    for name, case in current['cases'].items():
        earlier = baseline['cases'][name]
        assert case['observed'] == earlier['observed'] and case['runs'].keys() == earlier['runs'].keys()
        for run_id, run in case['runs'].items():
            for key in ('counts', 'effective_windows', 'per_reference', 'input_sha256', 'allele_identities',
                        'allele_abundance', 'integer_fields', 'script_sha256'):
                assert run[key] == earlier['runs'][run_id][key], (name, run_id, key)

    report = dict(tested_package=current['tested_package'], injected_cases={}, parameter_guards={})
    with zipfile.ZipFile(destination/'retained-evidence.zip', 'x', zipfile.ZIP_DEFLATED) as archive:
        for logfile in ('nodeids.txt', 'd3-tests.log', 'm81-tests.log', 'e6-tests.log'):
            archive.write(root/logfile, 'logs/'+logfile)
        for case in sorted((root/'failures').iterdir()):
            summary = load(case/'retention.json')
            manifest, = case.rglob('native_runs.json')
            cell = manifest.parent
            assert summary['verified_publication_withheld']
            assert not (case/'workflow/metrics/bc001/T1').exists()
            assert not (case/'workflow/workflow_manifest.json').exists()
            archive.write(manifest, case.name+'/native_runs.json')
            archive.write(case/'retention.json', case.name+'/retention.json')
            case_runs = {}
            for run in load(manifest)['runs']:
                run_id = run['id']
                positive = current['cases'][summary['case']]['runs'][run_id]
                direct = root/'direct'/(summary['case']+'-'+run_id.replace('/', '-'))
                script = cell/run['paths']['script']
                assert positive['script_sha256'] == sha(script) == run['sha256']['script']
                assert positive['input_sha256'] == [run['sha256'][k] for k in ('r1','r2')]
                assert positive['image_id'] == run['runtime_receipt']['image_id']
                assert run['execution_status'] == 'COMPLETED' and run['runtime_identity_status'] == 'VERIFIED'
                assert run['extraction_status'] == run['recount_status'] == 'PASS'
                direct_info, = (direct/'replay').rglob('CRISPResso2_info.json')
                original = cell/run['paths']['info']
                assert positive['direct_info_sha256'] == sha(direct_info)
                values = evidence(original)
                assert values == evidence(direct_info)
                for key, path in run['paths'].items():
                    f = cell/path
                    assert not f.is_symlink() and f.resolve().is_relative_to(cell)
                    if key != 'execution':
                        assert sha(f) == run['sha256'][key]
                    else:
                        execution = load(f)
                        assert execution['return_code'] == 0 and execution['argv'] == run['argv']
                    archive.write(f, case.name+'/'+path)
                case_runs[run_id] = dict(external_comparison='PASS', externally_replayed_case=summary['case'],
                    external_run=run_id, external_info_sha256=sha(direct_info), original_info_sha256=sha(original),
                    script_sha256=sha(script), effective_parameters_equal=True, ordered_references_and_windows_equal=True,
                    allele_abundances_equal=True, matching_integer_fields=len(values['counts']),
                    matching_allele_identities=len(values['alleles']))
            report['injected_cases'][case.name] = dict(injected_after=summary['injected_at'], published=False,
                                                      manifest_sha256=sha(manifest), runs=case_runs)
        for case in sorted((root/'historical-guards').iterdir()):
            cell, = case.glob('.rejected.incomplete-*')
            oracle = load(case/'oracle.json')
            assert not (case/'rejected').exists() and oracle['rejected'] and not oracle['reportable_result_created']
            info, = cell.rglob('CRISPResso2_info.json')
            native = load(info)
            assert native['running_info']['version'] == '2.3.4'
            assert load(cell/'execution.json')['return_code'] == 0
            files = [cell/'execution.json', cell/'input_R1.fastq.gz', cell/'input_R2.fastq.gz', info,
                     info.parent/native['running_info']['allele_frequency_table_zip_filename']]
            assert sha(info) == sha(case/'injected-child'/info.name)
            for path in files:
                archive.write(path, case.name+'/'+path.relative_to(cell).as_posix())
            archive.write(case/'oracle.json', case.name+'/oracle.json')
            report['parameter_guards'][case.name] = dict(expected_rejection=True, published=False, native_exit=0,
                qualified_baseline=oracle['qualified_metric'], resolved_parameter=native['running_info']['args']['value'][case.name],
                retained_artifacts={f.relative_to(cell).as_posix():sha(f) for f in files})
    assert len(report['injected_cases']) == 4 and sum(len(v['runs']) for v in report['injected_cases'].values()) == 7
    assert len(report['parameter_guards']) == 2
    (destination/'retention.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('qualification_directory', type=Path)
    parser.add_argument('evidence_directory', type=Path)
    options = parser.parse_args()
    collect_retention(options.qualification_directory.resolve(), options.evidence_directory.resolve())
