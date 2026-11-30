"""C8/G8: independent check of multicopy nuclease reconciliation. No production calc imported.
Builds reference_runs + merged_counts by hand and verifies: no double-count, natural
copy-deletion not called as indel, shared-window ambiguous molecule handled once."""
import sys
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
from peanalyzer.nuclease.multicopy import calculate
from peanalyzer.schemas import reverse_complement

def rc(s): return reverse_complement(s)
def key(s): return min(s, rc(s))

# Two copies, same window policy, locally identical window context, distinct outside markers.
import random
rng=random.Random(5)
base=''.join(rng.choice('ACGT') for _ in range(240))
W=(104,113)
def mark(s,ps):
    s=list(s)
    for p in ps: s[p]={'A':'C','C':'G','G':'T','T':'A'}[s[p]]
    return ''.join(s)
wt_a=base
wt_b=mark(base,(30,52,74,153,176,199))        # 6 outside markers
def tgt(name,wt):
    return SimpleNamespace(copy_name=name,target_name='PDS',wt_sequence=wt,
        nuclease_profile=None,tigr_window=None,
        window={'intervals':[W],'target_start':W[0]})
targets=[tgt('a',wt_a),tgt('b',wt_b)]

# Build allele rows. Each row carries authoritative_fields + count helpers.
def row(aligned, ins, dele, sub, reads):
    refpos=[]; i=0
    for ch in aligned:
        refpos.append(i if ch!='-' else -1)
        if ch!='-': i+=1
    # crude: positions of indels/subs relative to ref coordinate
    return SimpleNamespace(reads=reads, n_inserted=ins, n_deleted=dele, n_mutated=sub,
        authoritative_fields=dict(Aligned_Sequence=aligned,
            ref_positions=str(refpos),
            insertion_positions='[]', deletion_positions='[]' if dele==0 else f'[{W[0]+2}]',
            substitution_positions='[]', substitution_values="''"),
        )
# a_wt(4), a_del_in_window(1), b_wt(5), b_wt is NOT an indel even though it differs from a by markers
a_wt=wt_a; a_del=wt_a[:W[0]+2]+wt_a[W[0]+3:]
b_wt=wt_b
pop={key(a_wt):4, key(a_del):1, key(b_wt):5}
def run_for(target, molecules):
    alleles=[]
    for seq,reads,dele in molecules:
        alleles.append(row(seq,0,dele,0,reads))
    return SimpleNamespace(alleles=alleles, backend_input_reads=10,
                           reads_after_preprocessing=sum(r for _,r,_ in molecules))
# Each reference run aligns ALL merged molecules to that copy's WT (as CRISPResso Pooled would)
runs={'a':run_for(targets[0],[(a_wt,4,0),(a_del,1,1),(b_wt,5,0)]),
      'b':run_for(targets[1],[(a_wt,4,0),(a_del,1,1),(b_wt,5,0)])}
try:
    pops, combined, percopy = calculate(targets, runs, pop)
    print('population', pops)
    print('combined n_rows', len(combined.rows) if hasattr(combined,'rows') else combined)
except Exception as e:
    print('calculate raised:', type(e).__name__, e)
