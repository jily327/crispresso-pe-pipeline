"""Compare independent raw calls to fresh candidate output; all integer-cell dimensions enumerated."""
from pathlib import Path
import csv,gzip,json
from collections import Counter
root=Path(__file__).resolve().parent
load=lambda p:json.loads(p.read_text())
data=load(root/'results/eps_counts.json')
candidate=load(root/'candidate/candidate.json')['samples']
sizes=Counter(); miss=[]; all_counts=Counter()
def check(section,idx,obs,ref):
    sizes[section,'total']+=1; sizes[section,'nonzero']+=int(obs!=0)
    if obs!=ref:miss.append([section,idx,obs,ref])
for bc,r in candidate.items():
    c=Counter(data.get(bc,{})); assert c['pairs']==r['input_pairs']
    for method,tag in [('two_site_q30','joint'),('full_templates','full')]:
        for copy in ['combined','chr01g','chr17g','unresolved']:
            group=r[method]['unresolved_copy'] if copy=='unresolved' else r[method]['combined'] if copy=='combined' else r[method]['copies'][copy]
            for state in ['WT','A_only','B_only','AB']:
                check(method,(bc,copy,state),c[f'{tag}/{copy}/{state}'],group['counts'][state])
    for site in ('A','B'):
        x=c[site+'/combined/True']
        for field,val in [('numerator',x),('denominator',x+c[site+'/combined/False'])]:
            check('marginal',(bc,site,field),val,r['two_site_q30']['combined']['site_'+site][field])
    # In the developer comparator this reference is the candidate canonical classifier vs candidate full-call.
    for state in ['WT','AB']:
        check('canonical',(bc,state),c['full/combined/'+state],r['full_templates']['combined']['counts'][state])
alsw=Counter(); diff=Counter(); discrepancies=[]
from contextlib import ExitStack
from itertools import zip_longest
with ExitStack() as stack:
    readers=[csv.DictReader(stack.enter_context(gzip.open(root/f'results/alsw_{name}.csv.gz','rt'))) for name in ('independent','candidate','baseline')]
    for i,a,b in zip_longest(*readers):
        k=i['panel']; assert all(r['panel']==k and r['pairs_seen']==i['pairs_seen'] for r in (a,b))
        pred=i['product']; alsw[k,pred]+=1
        for lbl,row in [('candidate',a),('baseline',b)]:
            val=row['product']; val=val if val.startswith('exact_') else 'excluded'
            if val!=pred:
                diff[k,lbl]+=1
                if len(discrepancies)<20: discrepancies.append([k,lbl,i['pairs_seen'],pred,val,row['reason']])
        diff[k,'reason differences']+=int(a['reason']!=b['reason'])
out=dict(sizes={s:{k:sizes[s,k] for k in ('total','nonzero')} for s in sorted(set(x[0] for x in sizes))},disagreements=miss,barcode_pairs=sum(c['pairs'] for c in data.values()),known=sum(c['pairs'] for k,c in data.items() if '?' not in k),rare_AB={k:[c['pairs'],c.get('joint/combined/AB',0),c.get('full/combined/AB',0)] for k,c in data.items() if c.get('joint/combined/AB',0) or c.get('full/combined/AB',0)},alsw={'/'.join(k):v for k,v in alsw.items()},alsw_differences={'/'.join(k):v for k,v in diff.items()},example_differences=discrepancies)
(root/'results/comparison.json').write_text(json.dumps(out,indent=2))
