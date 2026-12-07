"""Call-path evidence: which peanalyzer functions run in collect_metrics per profile (sys.setprofile)."""
import json, os, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, os.environ['PEA_TESTS'])
from test_m4 import archive, collect  # noqa: F401,E402

WATCH = {'prepared_products', 'prepared_evidence', 'population_observability', 'backend_merge_reason_counts',
         'aligned_products', 'aligned_evidence', 'verify_routing_output', 'read_extension', 'insertion_products',
         'assess_pair', 'reconstruct_product', 'oriented_pair', 'parse_child', 'load_backend', 'evaluate_anchors',
         'geometry', 'native_reference', 'exact_haplotypes', 'audit_window', 'copy_routing_eligibility',
         'verify_analysis_output', 'reaggregate'}


def trace(fn):
    calls = Counter()
    def prof(frame, event, arg):
        if event == 'call':
            code = frame.f_code
            mod = frame.f_globals.get('__name__', '')
            if mod.startswith('peanalyzer') and code.co_name in WATCH:
                calls[f'{mod}.{code.co_name}'] += 1
    sys.setprofile(prof)
    try:
        fn()
    finally:
        sys.setprofile(None)
    return dict(sorted(calls.items()))


def test_trace(archive):
    out = {}
    out['advanced'] = trace(lambda: collect(archive))
    out['standard'] = trace(lambda: collect(archive, analysis_profile='standard', routing_root=None, copy_roots=None))
    Path(os.environ['TRACE_OUT']).write_text(json.dumps(out, indent=2) + '\n')
