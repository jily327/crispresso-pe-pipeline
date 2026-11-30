"""Exercise the public biological statistics API on the existing abstract measurement fixture."""
import csv,json,os,math
from pathlib import Path
from fractions import Fraction as F
from m5_fixtures import dataset,result_document,write_json
from peanalyzer.statistics import stats,exact_paired,exact_unpaired,benjamini_hochberg
root=Path(os.environ['AUD']); d=root/'controls'; d.mkdir()
inputs=dataset(d,replicates=2,targets=('T1',),paired=False)
for k,n,den in [('A001',1,10),('A002',90,100)]:
    write_json(d/f'{k}-T1.json',result_document('barcode-'+k,'T1',n,den))
def group(r): return next(g for g in r.group_summaries if g.metric_name=='total_precise_pe' and g.condition.treatment=='A')
r=stats(**inputs); g=group(r)
assert g.mean_biological_sample_fraction==.5 and math.isclose(g.sample_sd_biological_sample_fraction,math.sqrt(.32)) and g.pooled_read_fraction==91/110
p=inputs['samples_path']
rows=list(csv.DictReader(p.open()))
for row in rows: row['sample_role']='negative_control' if row['sample_name']=='A002' else 'experimental'
with p.open('w') as f:
    wr=csv.DictWriter(f,fieldnames=rows[0].keys()); wr.writeheader();wr.writerows(rows)
r=stats(**inputs); g=group(r)
res=dict(condition=g.model_dump(),contrasts=[x.model_dump() for x in r.contrasts if x.metric_name=='total_precise_pe'])
assert tuple(exact_unpaired([0,0],[1,1]))==(1,6,2)
assert tuple(exact_paired([1,1]))==(1,4,2)
assert benjamini_hochberg(dict(a=.02,b=.01,c=.9,d=.02))==dict(a=.08/3,b=.08/3,c=.9,d=.08/3)
res['exact_small_n']={'unpaired':'2/6','paired':'2/4','BH':[.08/3,.08/3,.9,.08/3]}
(root/'results/controls.json').write_text(json.dumps(res,indent=2))
