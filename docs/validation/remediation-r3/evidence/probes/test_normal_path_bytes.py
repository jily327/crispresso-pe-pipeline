"""Normal-path byte comparison: result.json and measurement catalog from the archive fixture."""
import hashlib, json, os, shutil, sys
from pathlib import Path
sys.path.insert(0, os.environ['PEA_TESTS'])
from test_m4 import archive, collect, panel  # noqa: F401,E402
import peanalyzer
from peanalyzer.backend.native_runs import write_native_runs
from peanalyzer.measurement_exports import rendered, make_document


def test_dump(archive, tmp_path):
    result = collect(archive)
    text = result.model_dump_json(indent=2)
    cell = tmp_path / 'cell'; cell.mkdir()
    shutil.copytree(archive / 'comparator', cell / 'comparator')
    (cell / 'result.json').write_text(text)
    sample = json.loads((archive / 'analysis/analysis_manifest.json').read_text())['samples']['1B']
    write_native_runs(cell, '1B', result.target_id, panel(), sample)
    files = rendered(make_document(cell, result))
    out = dict(package=peanalyzer.__file__, result_json_sha256=hashlib.sha256(text.encode()).hexdigest(),
               native_runs_sha256=hashlib.sha256((cell / 'native_runs.json').read_bytes()).hexdigest(),
               **{k + '_sha256': hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()})
    Path(os.environ['DUMP_OUT']).write_text(json.dumps(out, indent=2) + '\n')
    Path(os.environ['DUMP_OUT'] + '.result.json').write_text(text)
