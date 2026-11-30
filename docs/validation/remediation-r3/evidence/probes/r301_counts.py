import sys, json, tempfile
from pathlib import Path
sys.path.insert(0, '$REPO/tests')
import test_r3_haplotype_marker_quality as t
out = {}
for label, kw in [('150nt_none', dict(mate_length=150)), ('240nt_none', {}), ('150nt_lowQ_R1', dict(mate_length=150, low_quality='R1')), ('150nt_lowQ_R2', dict(mate_length=150, low_quality='R2'))]:
    with tempfile.TemporaryDirectory() as d:
        _, low, m = t._measure(Path(d), **kw)
        out[label] = {meth: dict(zip(('copies','unresolved','combined'), t._counts(m, meth))) for meth in ('full_templates','two_site_q30')}
        out[label]['low_quality_position'] = low
print(json.dumps(out, sort_keys=True))
