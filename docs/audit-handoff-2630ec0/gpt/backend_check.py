"""Independent backend recounts directly from FASTQ identifiers and complete allele strings."""
from pathlib import Path
from collections import Counter
import csv,io,zipfile,gzip,json
root=Path(__file__).resolve().parent
res=root/'results'
def allele_rows(z):
    with zipfile.ZipFile(z) as a:
        return list(csv.DictReader(io.StringIO(a.read('Alleles_frequency_table.txt').decode()),delimiter='\t'))
def load(p): return json.loads(p.read_bytes())
def rc(s):return s.translate(str.maketrans('ACGTN','TGCAN'))[::-1]
def key(s):return min(s,rc(s))
def nuc():
    results={}
    with zipfile.ZipFile(root/'repo/docs/validation/v110-nuclease/core-evidence.zip') as z:
        for mode in ('W2','W3','explicit_distinct'):
            r=json.loads(z.read(mode+'/result.json'))
            tables={}; m={}
            for copy in ('chr03g','chr13g'):
                pref=mode+'/'+copy+'/'
                info=json.loads(z.read(pref+'CRISPResso2_info.json'))
                table=allele_rows(io.BytesIO(z.read(pref+'Alleles_frequency_table.zip')))
                tables[copy]={key(v['Aligned_Sequence'].replace('-','')):v for v in table}
                lines=gzip.decompress(z.read(pref+'out.extendedFrags.fastq.gz')).decode().splitlines()
                m[copy]={h.split()[0]:key(s) for h,s in zip(lines[::4],lines[1::4])}
                assert len(m[copy])==len(lines)//4 and info['running_info']['version']=='2.3.4'
                iv=r['windows'][copy]['intervals']
                assert info['results']['refs']['Reference']['include_idxs']['value']==[i for a,b in iv for i in range(a,b+1)]
            assert m['chr03g']==m['chr13g']
            counts=Counter(); samples=Counter()
            for h,seq in m['chr03g'].items():
                label=h.removeprefix('@bc001_').rsplit('_',1)[0]
                samples[label]+=1
                if label=='unrelated': assert all(seq not in tb for tb in tables.values()); continue
                unknown=label.startswith('amb_')
                if unknown and mode=='explicit_distinct':continue
                event=label in ('a_ins','b_del_w2','amb_del') or (label=='b_del_w3' and mode!='W2')
                name='chr13g' if label.startswith('b_') else 'chr03g'
                for c in (tables if unknown else [name]):
                    row=tables[c][seq]
                    assert bool(int(row['n_inserted'])+int(row['n_deleted']))==event
                for scope in (['combined'] if unknown else ['combined',name]):
                    counts[scope,'n']+=event;counts[scope,'d']+=1
            results[mode]={k:[counts[k,'n'],counts[k,'d']] for k in ('combined','chr03g','chr13g')}
            for k,(n,d) in results[mode].items():
                val=(r['combined'] if k=='combined' else r['copies'][k])['metrics']['indel_fraction']
                assert [n,d]==[val['numerator'],val['denominator']]
    return results
def ext():
    d=root/'extension'; r=load(d/'routing/routing_manifest.json')
    t=next(x for x in r['targets'] if x['copy_name']=='copy2')
    donor=next(x for x in r['targets'] if x['copy_name']=='copy1')
    pe=t['prime_edited_sequence']; wt=t['wt_sequence']
    conv=pe[:140]+donor['prime_edited_sequence'][140]+pe[141:]
    types={wt:'WT',pe:'retained',conv:'converted'}
    def typ(s):return types.get(s,'other')
    z=next((d/'metrics/extension_alleles').rglob('Alleles_frequency_table.zip'))
    count=Counter()
    for row in allele_rows(z):count[typ(row['Aligned_Sequence'].replace('-',''))]+=int(row['#Reads'])
    # Reconstruct the fixture's 240-base complete product from fixed 150-base mates; 60-base overlap.
    prefix=d/'metrics/extension_alleles/copy2'
    physical=Counter()
    for a,b in zip(*(gzip.open(prefix/f'input_R{i}.fastq.gz','rt').read().splitlines()[1::4] for i in (1,2)),strict=True):
        b=rc(b); assert a[-60:]==b[:60]; physical[typ(a+b[60:])]+=1
    assert physical==count
    return count
def native():
    data={}
    for f in (root/'normalize').glob('*/copy1/output/*/CRISPResso2_info.json'):
        r=load(f); table=allele_rows(f.with_name('Alleles_frequency_table.zip'))
        counts=Counter()
        for row in table:counts[row['Reference_Name']]+=int(row['#Reads'])
        args=r['running_info']['args']['value']
        data[f.parents[3].name]=dict(PE=counts['Prime-edited'],aligned=sum(counts.values()),ordinary_and_special=counts,
                                         explicit=args['quantification_window_coordinates'],reference=r['results']['refs']['Reference']['include_idxs']['value'])
    return data
(res/'backend_checks.json').write_text(json.dumps(dict(nuclease=nuc(),extension=ext(),native=native()),indent=2))
