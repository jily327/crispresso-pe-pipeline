"""Local synthetic qualification, using the installed distribution in each environment."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

from peanalyzer import __version__
from peanalyzer.workflow import execute_workflow, verify_workflow_output

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tests'))
from m7_fixtures import fixture
from test_m7_integration import science


def identity(root):
    verify_workflow_output(root)
    data = science(root)
    data.pop('figures')  # SVG IDs and run-specific presentation are not scientific observations.
    for key, value in data['metrics'].items():
        native = value['target_metrics']['target_crispresso_native_pe']
        expected = dict(zip(('bc001','bc002','bc003','bc004'),(4,8,16,20)))
        if native['status']!='REPORTABLE' or (native['numerator'], native['denominator']) != (expected[key.split('/')[0]],24):
            raise ValueError('Unexpected synthetic anchor counts')
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    parser.add_argument('--backend', default='peanalyzer-crispresso')
    parser.add_argument('--baseline', type=Path, help='Completed synthetic v1.1.1 workspace')
    parser.add_argument('--workers', nargs='+', type=int, default=[1,2,4,8])
    parser.add_argument('--cache', choices=['both','on','off'],default='both')
    args=parser.parse_args()
    expected=identity(args.baseline) if args.baseline else None
    for workers in args.workers:
        for cache in ([True, False] if args.cache=='both' else [args.cache=='on']):
            name=f'{__version__}-w{workers}-cache{int(cache)}'
            path=args.directory.absolute()/name
            path.mkdir(parents=True, exist_ok=False)
            inputs=fixture(path/'inputs')
            inputs['crispresso']=args.backend
            if __version__=='1.1.1':
                if workers!=1 or cache:
                    parser.error('Use --workers 1 --cache off with 1.1.1')
            else:
                inputs.update(policy={'mode':'standard'},workers=workers,cache=cache)
            start=time.monotonic()
            execute_workflow(**inputs)
            wall=time.monotonic()-start
            current=identity(inputs['output'])
            expected=expected or current
            result=dict(run=name,wall_seconds=wall,science_sha256=current,equal=current==expected)
            print(json.dumps(result),flush=True)
            (path/'benchmark.json').write_text(json.dumps(result,indent=2)+'\n')
            if not result['equal']:
                raise ValueError('Scientific output differs')


if __name__=='__main__':
    main()
