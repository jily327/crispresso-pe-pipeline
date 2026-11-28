"""An interpretation failure after native Core exit must retain its exact output."""
import json
import os
from pathlib import Path

import pytest

from peanalyzer.demux_verify import sha256_file
from peanalyzer.nuclease import backend, multicopy, native_panel
from peanalyzer.workflow import execute_workflow
from peanalyzer.workflow_storage import WorkflowError
from test_nuclease_remediation import make_case


@pytest.mark.crispresso_integration
@pytest.mark.skipif(os.environ.get('M8_INTEGRATION') != '1', reason='requires actual pinned Core output')
@pytest.mark.parametrize('case,module,func,names', [
    ('single-W2', backend, 'parse_nuclease_child', ['single_reference']),
    ('multi-W2', native_panel, 'extract_native', ['native_panel']),
    ('multi-W2', backend, 'parse_nuclease_child', ['native_panel','references/chr03g']),
    ('multi-W2', multicopy, 'calculate', ['native_panel','references/chr03g','references/chr13g']),
])
def test_post_core_failure_preserves_inputs_outputs_and_replay(tmp_path,monkeypatch,case,module,func,names):
    base=Path(os.environ.get('NUCLEASE_FAILURE_OUTPUT',tmp_path))/f'{case}-{func}'
    base.mkdir(parents=True)
    opts,_=make_case(case,base,monkeypatch)
    opts['crispresso']=os.environ.get('M3_CORE_EXECUTABLE','CRISPResso')
    original=getattr(module,func)

    def fail_after_validating(*args,**kwargs):
        original(*args,**kwargs)
        raise ValueError('INJECTED_AFTER_NATIVE_SUCCESS')

    monkeypatch.setattr(module,func,fail_after_validating)
    with pytest.raises(WorkflowError,match='INJECTED_AFTER_NATIVE_SUCCESS'):
        execute_workflow(**opts)
    assert not (opts['output']/'metrics/bc001/T1').exists()
    assert not (opts['output']/'workflow_manifest.json').exists()
    retained,=base.glob('.workflow.metrics-attempt-*/.output.incomplete-*')
    assert not (retained/'result.json').exists()
    native=json.loads((retained/'native_runs.json').read_text())
    preparation=json.loads((opts['output']/'analysis/analysis_manifest.json').read_text())['samples']['bc001']
    assert sorted(r['id'] for r in native['runs'])==sorted(names)
    for row in native['runs']:
        assert (row['execution_status'],row['extraction_status'],row['recount_status'],row['runtime_identity_status'])==(
            'COMPLETED','PASS','PASS','VERIFIED')
        paths={k:retained/v for k,v in row['paths'].items()}
        execution=json.loads(paths['execution'].read_text())
        assert execution['argv']==row['argv'] and execution['return_code']==0 and execution['status']=='completed'
        assert paths['report'].is_file() and paths['alleles'].stat().st_size>0
        assert row['counts']['backend_input_reads']==preparation['pairs']
        for mate in ('r1','r2'):
            assert sha256_file(paths[mate])==preparation['files'][mate]['sha256']
        assert 'exec docker run' in paths['script'].read_text()
        assert all(sha256_file(paths[k])==v for k,v in row['sha256'].items())
    (base/'retention.json').write_text(json.dumps(dict(case=case,injected_at=func,
        preserved_native_runs=[dict(id=r['id'],input_reads=r['counts']['backend_input_reads'],hashes=r['sha256'],
                                    counts=r['counts'],runtime_identity_status=r['runtime_identity_status']) for r in native['runs']],
        verified_publication_withheld=True),indent=2)+'\n')
