import json, os, sys
from pathlib import Path
sys.path.insert(0, os.environ['PEA_TESTS'])
import test_m4 as t
from peanalyzer.demux_verify import sha256_file
root = Path(sys.argv[1]); t.qualify(root)
analysis = json.loads((root/'analysis/analysis_manifest.json').read_text())
routing = json.loads((root/'routing/routing_manifest.json').read_text())
for copy in ('copy1', 'copy2'):
    t.hydrate(t.EVIDENCE/f'm312/comparators/m31/{copy}', root/f'comparator/{copy}', analysis['samples']['1B'], 'analysis_manifest_sha256',
              sha256_file(root/'analysis/analysis_manifest.json'), root/'analysis', comparator=True)
    t.hydrate(t.EVIDENCE/f'm311/confident_core/{copy}', root/f'copies/{copy}', routing['cohorts'][copy], 'routing_manifest_sha256',
              sha256_file(root/'routing/routing_manifest.json'), root/'routing', comparator=False)
