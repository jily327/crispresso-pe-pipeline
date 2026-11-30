"""Independent FASTQ and reference recount. Run in an audit root with input/, ref/, repo/, results/."""
from pathlib import Path
import csv, gzip, json, hashlib
from collections import Counter, defaultdict
from itertools import zip_longest
from functools import lru_cache
root=Path(__file__).resolve().parent
res=root/'results'
def digest(x): return hashlib.sha256(x).hexdigest()
def rc(s): return s.translate(str.maketrans('ACGTN','TGCAN'))[::-1]
def fqs(path):
    with gzip.open(path,'rt') as f:
        while h:=f.readline():
            s=f.readline().strip().upper()
            assert h.startswith('@') and f.readline().startswith('+')
            q=f.readline().strip()
            assert len(q)==len(s)
            yield h.split()[0].removesuffix('/1').removesuffix('/2'),s,q
def fasta(p):
    return {r.splitlines()[0]:''.join(r.splitlines()[1:]) for r in p.read_text().split('>') if r}
def panels():
    combined={}
    m=json.loads((root/'ref/reference_manifest.json').read_text())
    ans={}
    for panel in m['reference_panels']:
        name=panel['panel_id']
        f=fasta(root/'ref'/f'{name}.fasta')
        seqs={}
        for t in panel['reference_copies']:
            c=t['copy_id']
            w,p=t['wt_sequence'],t['intended_pe_sequence']
            for seq,state,key in [(w,'WT','wt_sha256'),(p,'intended_PE','intended_pe_sha256')]:
                assert digest(seq.encode())==t[key] and len(seq)==panel['amplicon_length_bp']
                assert f[f'{name}|{c}|{state}|length={len(seq)}']==seq
            sites=[i for i,(x,y) in enumerate(zip(w,p,strict=True)) if x!=y]
            assert t['mutations']==[dict(position_0based=i,wt=w[i],edited=p[i]) for i in sites]
            seqs[c,'WT']=w
            seqs[c,'AB']=p
            if len(sites)==2:
                for i,k in zip(sites,['A_only','B_only']):
                    seqs[c,k]=w[:i]+p[i]+w[i+1:]
        ans[name]=seqs
        combined.update(f)
    assert combined==fasta(root/'ref/ALL_panels.fasta')
    sha={p.name:digest(p.read_bytes()) for p in (root/'input').iterdir()}
    assert sha==json.loads((root/'repo/docs/validation/epsps-real/input-sha256.json').read_text())
    for f in m['current_EPSPS_FASTQ_files']:
        assert sha[f['filename']]==f['sha256'] and (root/'input'/f['filename']).stat().st_size==f['size_bytes']
    (res/'hashes.json').write_text(json.dumps(sha,indent=2))
    return ans
def pairset(name):
    seen=set()
    paths=[next((root/'input').glob(name+'*R'+str(i)+'.fastq.gz')) for i in [1,2]]
    for a,b in zip_longest(*map(fqs,paths)):
        assert a and b and a[0]==b[0] and a[0] not in seen
        seen.add(a[0])
        yield a,b
@lru_cache(maxsize=None)
def geometrically_unique(s,l,r):
    a,b=s[:l],s[-r:]
    overlap=len(a)+len(b)-len(s)
    if overlap<10: return False
    return not any(a.endswith(b[:i]) for i in range(1,min(len(a),len(b))+1)
                   if i!=overlap and (i>=4 or (i<overlap and 2*i>=overlap)))
def product(a,b,seqs):
    # Template-first positional test, requiring continuous evidence on every coordinate.
    if not a or not b: return None
    hits=[k for k,s in seqs.items() if s.startswith(a[:len(s)]) and s.endswith(b[-len(s):])]
    if len(hits)!=1 or not all(geometrically_unique(s,len(a),len(b)) for s in seqs.values()): return None
    if any(s in a[1:] or s in b[:-1] for s in seqs.values()) and any(len(t)<max(len(a),len(b)) for t in seqs.values()): return None
    return hits[0]
def main():
    defs=panels()
    cats=[{},{}]
    for row in csv.DictReader((root/'repo/src/peanalyzer/barcode_sets/qi_hitom_v1.csv').open()):
        cats[row['direction']=='reverse'][row['sequence']]=row['barcode_id'][1:]
    eps=defs['EPSPS_284bp']
    motifs={}
    for label,positions in [('joint',[146,157]),('A',[146]),('B',[157])]:
        start=min(positions)-12; stop=max(positions)+13
        motifs[label]={s[start:stop]:(k[1] if label=='joint' else s[positions[0]]=='A') for k,s in eps.items()}
    def assay(s,q,label):
        words=motifs[label]; hits=[]
        for word,c in words.items():
            ix=s.find(word)
            if ix<0: continue
            if s.find(word,ix+1)>=0: return None
            hits.append((c,min(q[ix+12],q[ix+len(word)-13])))
        if len(hits)==1 and hits[0][1]>='?': return hits[0][0]
    tall=defaultdict(Counter); offsets=Counter(); fp=Counter()
    for (_,s,q),(_,t,u) in pairset('EPSPS'):
        bc=cats[0].get(s[:9],'?')+cats[1].get(t[:9],'?'); c=tall[bc]; c['pairs']+=1
        for mate,raw in [('R1',s),('R2',t)]:
            for strand,template in [('+',eps['chr01g','WT']),('-',rc(eps['chr01g','WT']))]:
                w=template[:16]; start=raw.find(w,0,95)
                if 0<=start<80 and raw.find(w,start+1,95)<0: offsets[mate,strand,start]+=1
        a,b=t[27:],rc(s[26:]); qa,qb=u[27:],q[26:][::-1]
        mers={copy:[v[i:i+15] for i in (99,226)] for (copy,st),v in eps.items() if st=='WT'}
        copyhits=[k for k,words in mers.items() if all(x.count(w)==1 for x in [a,b] for w in words)
                  and all(w not in x for other,ws in mers.items() if other!=k for w in ws for x in [a,b])]
        cp=copyhits[0] if len(copyhits)==1 else 'unresolved'
        for label in motifs:
            h,j=assay(a,qa,label),assay(b,qb,label)
            if h is not None and h==j:
                c[f'{label}/{cp}/{h}']+=1
                c[f'{label}/combined/{h}']+=1
        k=product(a,b,eps)
        if k:
            cp,st=k; c[f'full/{cp}/{st}']+=1; c[f'full/combined/{st}']+=1
        if bc=='1A':
            tw={k:s for k,s in eps.items() if k[1] in ('WT','AB')}
            for tr in (26,27):
                for name,l,r in [('acq',s[tr:],rc(t[27:])),('swap',t[27:],rc(s[tr:]))]:
                    x=product(l,r,tw)
                    if x: fp[f'{tr}/{name}/{x[1]}']+=1
    (res/'eps_counts.json').write_text(json.dumps(tall,indent=2,sort_keys=True))
    (res/'offsets.json').write_text(json.dumps({'/'.join(map(str,k)):v for k,v in offsets.items()},indent=2))
    (res/'boundary.json').write_text(json.dumps(fp,indent=2))
    with gzip.open(res/'alsw_independent.csv.gz','wt') as f:
        out=csv.writer(f); out.writerow(['panel','pairs_seen','product'])
        for i,((_,s,_),(_,t,_)) in enumerate(pairset('ALSW'),1):
            for name,tr in [('ALSW_211bp',69),('ALSW_253bp',27)]:
                k=product(s[tr:],rc(t[27:]),defs[name])
                out.writerow((name,i,('exact_WT' if k[1]=='WT' else 'exact_PE') if k else 'excluded'))
if __name__=='__main__': main()
