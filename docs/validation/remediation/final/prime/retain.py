"""Exercise final-wheel PE publication when a supplementary stage fails after genuine Core."""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

from peanalyzer.backend.native_runs import verify_native_runs
from peanalyzer.demux_verify import sha256_file
from peanalyzer.metrics.production import run_metrics, RUNTIME_DIGEST
from peanalyzer.schemas import Target
from peanalyzer.workflow_publication import publish_metrics


def main(case, scratch, core, receipt):
    scratch.mkdir(exist_ok=False,parents=True)
    workspace=scratch/'workspace'
    workspace.mkdir()
    shutil.copytree(case/'after/prepared', workspace/'analysis')
    route=case/'after/routing'
    data=json.loads((route/'routing_manifest.json').read_bytes())
    targets=[Target.model_validate(t) for t in data['targets']]
    sample=json.loads((workspace/'analysis/analysis_manifest.json').read_bytes())['samples']['1B']
    plan=SimpleNamespace(output=str(workspace),samples=[{'barcode_id':'1B'}],expected_samples=['1B'],
                         normalized_options={'native_runs_contract':'native-runs-v1'},
                         backend_identity=SimpleNamespace(executable=str(core)))
    node=SimpleNamespace(sample_id='1B',target_name='T1',output_path='metrics/1B/T1',stage_id='retention')
    def fail_after_native(**kwargs):
        measured=run_metrics(**kwargs)
        assert measured.anchor_evidence['backend_metrics']['A']['native']['numerator']==50
        raise RuntimeError('INJECTED_AFTER_GENUINE_PE_SUCCESS')
    try:
        publish_metrics(plan,node,fail_after_native,analysis_root=workspace/'analysis',sample_id='1B',
                        targets=targets,analysis_id='F01-final-retention',routing_root=route,runtime_digest=RUNTIME_DIGEST)
    except RuntimeError as error:
        assert str(error)=='INJECTED_AFTER_GENUINE_PE_SUCCESS',str(error)
    else:
        raise AssertionError('Expected downstream failure')
    assert not (workspace/node.output_path).exists()
    attempt,=scratch.glob('.workspace.metrics-attempt-*')
    retained=attempt/'output'
    index=verify_native_runs(retained,'1B','T1',targets,sample)
    run,=index['runs']
    assert run['id']=='comparator/A' and run['runtime_identity_status']=='VERIFIED'
    paths={k:retained/v for k,v in run['paths'].items()}
    for key,digest in run['sha256'].items(): assert sha256_file(paths[key])==digest
    assert (run['counts']['backend_input_reads'],run['counts']['numerator'],run['counts']['denominator'])==(100,50,100)
    source=Path(__file__).resolve().parents[2]/'direct_parity.py'
    spec=importlib.util.spec_from_file_location('standalone_native_counts', source)
    oracle=importlib.util.module_from_spec(spec);spec.loader.exec_module(oracle)
    direct,=(case/'direct/f01-comparator-A/replay').rglob('CRISPResso2_info.json')
    previous=json.loads((case/'direct/f01-comparator-A/parity.json').read_bytes())
    assert previous['input_sha256']==[run['sha256']['r1'],run['sha256']['r2']]
    counted=oracle.evidence(direct)
    assert oracle.evidence(paths['info'])==counted
    receipt.write_text(json.dumps(dict(case='F01',native_pairs=run['counts']['backend_input_reads'],
        native=[run['counts']['numerator'],run['counts']['denominator']],stage_exception='INJECTED_AFTER_GENUINE_PE_SUCCESS',
        final_cell_published=False,native_status=run['execution_status'],recount=run['recount_status'],
        runtime=run['runtime_identity_status'],digest=run['required_image'],
        original_files_sha256=run['sha256'],retained_manifest_sha256=sha256_file(retained/'native_runs.json'),
        standalone_info_sha256=sha256_file(direct),same_integer_fields=len(counted['counts']),
        same_allele_identities=len(counted['alleles']),same_effective_args_and_refs=True),indent=2)+'\n')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('case','scratch','core','receipt'):p.add_argument(name,type=Path)
    a=p.parse_args();main(a.case,a.scratch,a.core,a.receipt)
