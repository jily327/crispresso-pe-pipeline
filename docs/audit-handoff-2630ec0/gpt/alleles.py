"""Independent allele weighting, explicit window check, and local equal-score placement search."""
from pathlib import Path
from collections import Counter
import csv,json,io,re,zipfile
root=Path(__file__).resolve().parent
panels=json.loads((root/'ref/reference_manifest.json').read_text())['reference_panels'][-1]['reference_copies']
def table(p):
    return list(csv.DictReader(p.open(),delimiter='\t'))
def state(ref,q):
    at=[q[i] for i,x in enumerate(ref) if x!='-']
    return ''.join(at[i] for i in (146,157))
def shifted(gapped,other):
    # All one-column shifts of a complete internal gap run, leaving gap number,
    # length, flanking gaps, substitution score, query and reference intact.
    for m in re.finditer('-+',gapped):
        a,b=m.span()
        if a<2 or b+1>=len(gapped): continue
        for old,new in ((a-1,b-1),(b,a)):
            if set((gapped[old],other[old],other[new]))-set('ACGT'): continue
            if (gapped[old]==other[old])!=(gapped[old]==other[new]):continue
            v=list(gapped); v[new],v[old]=v[old],v[new]
            if len(re.findall('-+',''.join(v)))==len(re.findall('-+',gapped)):
                yield ''.join(v)
def assess(path):
    info=json.loads((path/'CRISPResso2_info.json').read_text())
    refs=info['results']['refs']; keys={x['copy_id']:x for x in panels}
    for n,r in refs.items():
        assert r['sequence']==keys[n]['wt_sequence'] and r['include_idxs']['value']==[146,157] and not any(r['gap_incentive']['value'])
    counts=Counter(); missing=Counter(); ambiguous_placements=Counter(); exact=0
    with zipfile.ZipFile(path/'Alleles_frequency_table.zip') as z:
        for row in csv.DictReader(io.TextIOWrapper(z.open('Alleles_frequency_table.txt')),delimiter='\t'):
            name=row['Reference_Name']; n=int(row['#Reads'])
            if name not in refs: missing[name]+=n;continue
            r,q=row['Reference_Sequence'],row['Aligned_Sequence']
            key=state(r,q);counts[key]+=n
            exact+=n*(q.replace('-','')==keys[name]['intended_pe_sequence'])
            if '-' in r or '-' in q:
                alt={state(r,t) for t in shifted(q,r)}|{state(t,q) for t in shifted(r,q)}
                if alt-{key}: ambiguous_placements[key+'→'+','.join(sorted(alt-{key}))]+=n
    return dict(mapping=table(path/'CRISPResso_mapping_statistics.txt')[0],bases=dict(counts),exceptional=dict(missing),exact_ab=exact,one_step_ambiguity=dict(ambiguous_placements),backend_version=info['running_info']['version'],windows=[146,157])
out={k:assess(root/p) for k,p in [('acquisition','acq/CRISPResso_on_direct'),('swapped','frozen/CRISPResso_on_1A'),('all_recognized_swapped','frozen/CRISPResso_on_all_known'),('adversarial','gap/core/CRISPResso_on_sites')]}
(root/'results/alleles.json').write_text(json.dumps(out,indent=2))
