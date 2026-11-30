"""Two editors install the intended edit in the SAME 20% of molecules.
Editor B additionally makes indel / partial-edit byproducts. What does 'Precise edit %' say?"""
import gzip, tempfile
from pathlib import Path
from common import substitution_target, pair, rand
from peanalyzer.metrics.products import prepared_products
from peanalyzer.statistics import exact_unpaired

target, wt, pe = substitution_target()
deletion = wt[:85] + wt[95:]                       # 10-nt deletion byproduct at the nick
partial = pe[:94] + wt[94] + pe[95:]               # 2 of 3 intended substitutions installed
plus_extra = pe[:110] + ('A' if pe[110] != 'A' else 'C') + pe[111:]  # PE + unintended substitution


def run(composition):
    with tempfile.TemporaryDirectory() as d:
        pairs = [pair(f'{kind}{i}', mol, 123, 123) for kind, (mol, n) in composition.items() for i in range(n)]
        paths = [Path(d) / f'R{m}.fastq.gz' for m in (1, 2)]
        for m, p in enumerate(paths):
            p.write_bytes(gzip.compress(b''.join(x[m].to_bytes() for x in pairs), mtime=0))
        return prepared_products(paths, [target])


samples = {
    'Editor A (clean)':          dict(pe=(pe, 20), wt=(wt, 80)),
    'Editor B (dirty)':          dict(pe=(pe, 20), wt=(wt, 20), deletion=(deletion, 40), partial=(partial, 10), extra=(plus_extra, 10)),
}
print(f'{"sample":<26}{"true PE/all":>12}{"Precise edit %":>16}{"excluded":>10}')
for name, comp in samples.items():
    p = run(comp)
    total = sum(n for _, n in comp.values())
    print(f'{name:<26}{20/total:>12.0%}{p.exact_pe/(p.exact_pe+p.exact_wt):>16.0%}{p.denominator_exclusions:>10}')

# Three replicate-level fractions per editor, same 'true' efficiency (~20%), B dirtier.
a = [20/100, 19/100, 21/100]
b = [20/40, 19/41, 21/39]       # exact PE / (exact WT + exact PE) under B's byproduct load
effect, space, extreme = exact_unpaired(a, b)
print(f'M5 contrast B-A on Precise edit %: effect = {float(effect):+.1%}, permutation p = {extreme}/{space}')
