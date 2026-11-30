"""C2: is the new orientation detection state-dependent (WT easier to orient than PE)?"""
import random, sys
from collections import Counter
from peanalyzer.fastq import FastqRecord
from peanalyzer.observability import assess_pair
from peanalyzer.schemas import Target, reverse_complement

def rec(seq,m): return FastqRecord(f'@r/{m}\n'.encode(),(seq+'\n').encode(),b'+\n',('I'*len(seq)+'\n').encode())
def pair(mol,L,R,swap=False):
    a,b = rec(mol[:L],1), rec(reverse_complement(mol[-R:]),2)
    return (b,a) if swap else (a,b)

rng=random.Random(int(sys.argv[1]) if len(sys.argv)>1 else 3)
tally=Counter(); examples=[]
for trial in range(300):
    n=rng.choice([160,200,240])
    wt=''.join(rng.choice('ACGT') for _ in range(n))
    site=n//2
    pe=list(wt); 
    for o in (0,1): pe[site+o]={'A':'C','C':'G','G':'T','T':'A'}[wt[site+o]]
    pe=''.join(pe)
    t=Target(target_name='T',copy_name='A',wt_sequence=wt,prime_edited_sequence=pe,
             pegRNA_spacer=wt[site-25:site-5],pegRNA_extension=reverse_complement(pe[site-15:site+15]))
    for swap in (False,True):
        r={}
        for st,mol in (('WT',wt),('PE',pe)):
            a=assess_pair(pair(mol,n,n,swap),[t])
            r[st]=(a['canonical'],a['reason'],a['forward_mate'])
        key=('swapped' if swap else 'normal', r['WT'][0], r['PE'][0])
        tally[key]+=1
        if r['WT'][0]!=r['PE'][0] and len(examples)<5: examples.append((swap,r))
for k,v in sorted(tally.items()): print(k,v)
for e in examples: print('ASYMMETRIC',e)
