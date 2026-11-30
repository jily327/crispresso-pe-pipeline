import os,csv,gzip,json
from pathlib import Path
from test_intended_sites_workflow import prepare
from peanalyzer.workflow import execute_workflow,verify_workflow_output
root=Path(os.environ['AUD']);d=root/'gate'
o=prepare(d/'inputs')
t=next(csv.DictReader(o['targets'].open()));w=t['wt_sequence'];p=t['prime_edited_sequence']
rc=lambda s:s.translate(str.maketrans('ACGT','TGCA'))[::-1]
for i,bar in [(1,'AAAAAAAA'),(2,'CCCCCCCC')]:
    with gzip.open(o['r'+str(i)],'wt') as f:
        for j,(s,l,r) in enumerate([(w,150,150)]*10+[(p,150,150)]*5+[(w,154,119)]):
            v=bar+(s[:l] if i==1 else rc(s[-r:]))
            f.write(f'@geo{j}/{i}\n{v}\n+\n'+len(v)*'I'+'\n')
o['crispresso']=os.environ['M3_CORE_EXECUTABLE']
execute_workflow(**o);verify_workflow_output(o['output'])
path=o['output']/'metrics/bc001/T1'
r=json.loads((path/'result.json').read_text()); sites=json.loads((path/'intended_sites.json').read_text())
def borders(t,l,r):
    a,b=t[:l],t[-r:]
    return [i for i in range(1,min(l,r)+1) if a.endswith(b[:i])]
(root/'results/gate.json').write_text(json.dumps(dict(canonical=r['target_metrics']['total_precise_pe'],supplementary=sites['exact_double_edit_fraction'],supplementary_status=sites['status'],borders={s:borders(t,154,119) for s,t in [('WT',w),('PE',p)]}),indent=2))
