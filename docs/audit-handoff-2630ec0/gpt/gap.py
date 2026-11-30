"""Ambiguity at EPSPS site A; unchanged supplied panel. Includes direct Core and candidate reporting."""
import os,json,csv,gzip,io
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile
from peanalyzer.backend.intended_sites import run_core_sites,_observe
from peanalyzer.backend.pooled import resolve_executable
from peanalyzer.docker_runtime import IMAGE
root=Path(os.environ['AUD']); d=root/'gap'; d.mkdir()
p=json.loads((root/'ref/reference_manifest.json').read_text())['reference_panels'][-1]
targets=[SimpleNamespace(copy_name=x['copy_id'],wt_sequence=x['wt_sequence'],prime_edited_sequence=x['intended_pe_sequence']) for x in p['reference_copies']]
w=targets[0].wt_sequence
pe=targets[0].prime_edited_sequence
assert w[145:147]=='GG' and pe[146]=='A'
# One observed A replaces GG, and site B also carries the intended base.
v=pe[:145]+pe[146:]
rc=lambda s:s.translate(str.maketrans('ACGT','TGCA'))[::-1]
for i in (1,2):
    with (d/f'R{i}.fq').open('w') as f:
        for j,s in enumerate([w]*10+[v]*5):
            seq=s[:180] if i==1 else rc(s[-180:])
            f.write(f'@gap{j}/{i}\n{seq}\n+\n'+len(seq)*'I'+'\n')
out=run_core_sites(targets=targets,r1=d/'R1.fq',r2=d/'R2.fq',input_pairs=15,core=resolve_executable(os.environ['M3_CORE_EXECUTABLE']),runtime_digest=IMAGE,output=d/'core',windows={t.copy_name:'146-146_157-157' for t in targets})
alternatives=[]
for pos in [145,146]:
    aligned=v[:pos]+'-'+v[pos:]
    assert aligned.replace('-','')==v
    c=Counter()
    _observe({'Reference_Sequence':w,'Aligned_Sequence':aligned},(w,pe,[146,157]),5,c)
    alternatives.append(dict(gap=pos,matches=sum(a==b for a,b in zip(w,aligned)),mismatches=sum(a!=b and b!='-' for a,b in zip(w,aligned)),site_A=aligned[146],classification=dict(c)))
child=d/'core/CRISPResso_on_sites'
with ZipFile(child/'Alleles_frequency_table.zip') as z:
    rows=list(csv.DictReader(io.TextIOWrapper(z.open('Alleles_frequency_table.txt')),delimiter='\t'))
actual=[(r['Reference_Name'],r['#Reads'],r['Aligned_Sequence'][143:150]) for r in rows]
(root/'results/gap.json').write_text(json.dumps(dict(report_status=out['status'],report=out['combined'],equivalent_placements=alternatives,native_rows=actual,expected={'site_A':[0,10],'site_B':[5,15],'joint_assessable':10,'unassessable':5}),indent=2))
