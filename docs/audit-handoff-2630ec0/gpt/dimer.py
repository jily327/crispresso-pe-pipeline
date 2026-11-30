"""Known-truth fragments from an unchanged, existing qualification reference; test the full workflow."""
import csv,gzip,json,os
from pathlib import Path
from m7_fixtures import fixture
from peanalyzer.workflow import execute_workflow,verify_workflow_output
from peanalyzer.observability import reconstruct
from types import SimpleNamespace
from peanalyzer.observability import assess_pair
root=Path(os.environ['AUD'])
d=root/'dimer_run'
opt=fixture(d/'input',samples=1,copies=1,reads=0)
t=next(csv.DictReader(opt['targets'].open()))
wt,pe=t['wt_sequence'],t['prime_edited_sequence']
rc=lambda s:s.translate(str.maketrans('ACGT','TGCA'))[::-1]
for x in range(8,46):
    n=len(pe)+x
    true=pe+pe
    left,right=true[:n],true[-n:]
    if reconstruct(left,right)[0]!=true: continue
    call=assess_pair(tuple(SimpleNamespace(sequence=s.encode()) for s in (left,rc(right))),[SimpleNamespace(copy_name='copy1',wt_sequence=wt,prime_edited_sequence=pe)])
    if call['canonical']=='exact_PE': break
else: raise ValueError('no conflicting read length')
print('retained length',n,'untrimmed true reconstruction',len(true),flush=True)
for mate,bc in [(1,'AAAAAAAA'),(2,'CCCCCCCC')]:
    with gzip.open(opt['r'+str(mate)],'wt') as f:
        for i,molecule in enumerate([wt]*10+[true]*5):
            s=bc+(molecule[:n] if mate==1 else rc(molecule[-n:]))
            f.write(f'@truth{i}/{mate}\n{s}\n+\n'+len(s)*'I'+'\n')
opt['crispresso']=os.environ['M3_CORE_EXECUTABLE']
execute_workflow(**opt)
verify_workflow_output(opt['output'])
result=json.loads(next((opt['output']/'metrics').rglob('result.json')).read_text())
print('VERIFY PASS',result['target_metrics'],flush=True)
(root/'results/dimer.json').write_text(json.dumps(dict(reference_length=len(pe),dimer_length=len(true),dimer_mate_length=n,expected=[0,10],target=result['target_metrics'],verified=True),indent=2))
