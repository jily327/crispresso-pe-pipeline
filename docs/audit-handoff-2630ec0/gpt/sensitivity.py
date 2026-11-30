from recount import pairset,rc,panels,product,root
from collections import Counter
import json,csv
from functools import lru_cache
defs=panels()
report=Counter(); retention=Counter()
@lru_cache(maxsize=64000)
def alternative(a,b,L):
    ov=[i for i in range(1,min(len(a),len(b))+1) if a.endswith(b[:i])]
    long=[i for i in ov if i>=10]
    if len(long)!=1:return False
    k=long[0]
    return len(a)+len(b)-k!=L and not any(i<k and (i>=4 or 2*i>=k) for i in ov)
for name in ['EPSPS','ALSW']:
    for (_,s,q),(_,t,u) in pairset(name):
        if name=='EPSPS' and not(s.startswith('GCTTGCGTT') and t.startswith(next(r['sequence'] for r in csv.DictReader((root/'repo/src/peanalyzer/barcode_sets/qi_hitom_v1.csv').open()) if r['barcode_id']=='RA'))):continue
        ps=[('EPSPS_284bp',t[27:],rc(s[26:]))] if name=='EPSPS' else [(k,s[tr:],rc(t[27:])) for k,tr in [('ALSW_211bp',69),('ALSW_253bp',27)]]
        for panel,a,b in ps:
            ds=defs[panel]; k=product(a,b,ds)
            if not k:continue
            state=k[1]; L=len(ds[k]); report[panel,state,'all']+=1
            if max(len(a),len(b))>L:
                report[panel,state,'overlong']+=1
                report[panel,state,'alternative']+=alternative(a,b,L)
            if name=='EPSPS':
                word=ds[k][134:170]
                a0=a.find(word);b0=b.find(word)
                if min(a0,b0)>=0:
                    qual=min(u[27:][a0+i] for i in [12,23])
                    qual=min(qual,min(q[26:][::-1][b0+i] for i in [12,23]))
                    retention[state,'joint Q30 given full']+=(qual>='?')
                retention[state,'full']+=1
(root/'results/sensitivity.json').write_text(json.dumps({k:{'/'.join(a):b for a,b in v.items()} for k,v in [('counts',report),('retention',retention)]},indent=2))
