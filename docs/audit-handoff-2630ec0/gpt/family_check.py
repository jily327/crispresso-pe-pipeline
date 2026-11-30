"""Fixed-length synthetic family distances compared with candidate results on stored products."""
import json,os,csv,io,zipfile
from pathlib import Path
from collections import Counter
from peanalyzer.metrics.family import aggregate_family
root=Path(os.environ['AUD']); out={}
for case,path in [('m3',root/'m4/m3/m4/result.json'),('dimer',root/'dimer_run/workflow/metrics/bc001/T1/result.json')]:
    ev=json.loads(path.read_text())['product_evidence']['target']
    for limit in [0,1]:
        by=Counter()
        for x in ev['products']:
            s=x['sequence']
            if not s or not x['assessable']:continue
            d=[]
            for t in ev['targets']:
                w,p=t['wt_sequence'],t['prime_edited_sequence']
                if len(w)!=len(p) or len(s)!=len(w):continue
                changes=[i for i in range(len(w)) if w[i]!=p[i]]
                for tag,seq in [('WT',w),('PE',p)]:
                    errors=sum(a!=b for a,b in zip(s,seq))
                    if errors<=limit and all(seq[i]==s[i] for i in changes):d.append((errors,tag))
            if d:
                labels={tag for err,tag in d if err==min(x[0] for x in d)}
                if len(labels)==1:by[labels.pop()]+=x['count']
        a=aggregate_family(ev,dict(policy_id='audit',max_extra_substitutions=limit,max_extra_indel_events=0))
        out[case+str(limit)]=dict(expected_given_stored_strings=[by['PE'],sum(by.values())],actual=[a.numerator,a.denominator],status=a.status)
edge={}
for d in (root/'repo/docs/validation/m8/backend').iterdir():
    with zipfile.ZipFile(d/'Alleles_frequency_table.zip') as z:
        rows=list(csv.DictReader(io.TextIOWrapper(z.open('Alleles_frequency_table.txt')),delimiter='\t'))
    events=Counter()
    for row in rows:events[int(row['n_inserted']),int(row['n_deleted']),int(row['n_mutated'])]+=int(row['#Reads'])
    edge[d.name]={'/'.join(map(str,k)):v for k,v in events.items()}
(root/'results/family_edge.json').write_text(json.dumps(dict(family=out,window_fixtures=edge),indent=2))
