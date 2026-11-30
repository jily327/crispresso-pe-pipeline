import hashlib, json, os, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, os.environ['PEA_TESTS'])
import test_m4 as t
import peanalyzer
from peanalyzer.backend.native_runs import write_native_runs
from peanalyzer.measurement_exports import rendered, make_document
root, out = Path(sys.argv[1]), Path(sys.argv[2])
result = t.collect(root)
result.provenance.software.pop('git_dirty', None) if isinstance(result.provenance.software, dict) else None
text = result.model_dump_json(indent=2)
with tempfile.TemporaryDirectory(dir=out.parent) as d:
    cell = Path(d) / 'cell'; cell.mkdir()
    shutil.copytree(root / 'comparator', cell / 'comparator')
    (cell / 'result.json').write_text(text)
    sample = json.loads((root / 'analysis/analysis_manifest.json').read_text())['samples']['1B']
    write_native_runs(cell, '1B', result.target_id, t.panel(), sample)
    files = rendered(make_document(cell, result))
    nr = (cell / 'native_runs.json').read_bytes()
out.write_text(json.dumps(dict(package=peanalyzer.__file__, result_json_sha256=hashlib.sha256(text.encode()).hexdigest(),
    native_runs_sha256=hashlib.sha256(nr).hexdigest(), **{k+'_sha256': hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()}), indent=2)+'\n')
Path(str(out)+'.result.json').write_text(text)
