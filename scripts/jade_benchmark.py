"""Isolated runs against installed wheels. No real sample inputs accepted."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

from peanalyzer import __version__
from peanalyzer.workflow import execute_workflow, verify_workflow_output, software_identity

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tests'))
from m7_fixtures import fixture
from test_m7_integration import science


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(data):
    return sha(json.dumps(data,sort_keys=True).encode())


def read(path):
    return json.loads(path.read_text())


def save(path,data):
    with path.open('x') as stream:
        json.dump(data,stream,indent=2,sort_keys=True)
        stream.write('\n')


def expected_counts(truth):
    numerator=Counter(row['sample'] for row in truth if row['pe'])
    return {sample:(numerator[sample],count) for sample,count in
            Counter(row['sample'] for row in truth).items()}


def identity(root, expected=None):
    verify_workflow_output(root)
    data=science(root)
    data.pop('figures')
    counts={}
    for key,value in data['metrics'].items():
        sample=key.split('/')[0]
        native=value['target_metrics']['target_crispresso_native_pe']
        if native['status']!='REPORTABLE' or sample in counts:
            raise ValueError(f'Invalid synthetic observation {sample}')
        counts[sample]=(native['numerator'],native['denominator'])
    if not counts or (expected is not None and counts!=expected):
        raise ValueError('Synthetic observation inventory or integer counts differ')
    alleles={}
    for path in sorted((root/'metrics').rglob('Alleles_frequency_table.zip')):
        with ZipFile(path) as archive:
            alleles[str(path.relative_to(root))]={n:sha(archive.read(n)) for n in archive.namelist()}
    if not alleles:
        raise ValueError('Missing native allele evidence')
    return dict(science=digest(data),native=digest(counts),alleles=digest(alleles),
                allele_tables=len(alleles),sections={k:digest(v) for k,v in data.items()})


def inventory(folder):
    return {f.name:sha(f.read_bytes()) for f in sorted(folder.iterdir()) if f.is_file()}


def trial(path):
    spec=read(path/'spec.json')
    source=path.parent/'inputs'
    if spec['inputs']!=inventory(source):
        raise ValueError('Benchmark inputs changed')
    legacy=spec['legacy']
    if __version__!=('1.1.1' if legacy else '1.2.1'):
        raise ValueError('Select the correct installed environment')
    from peanalyzer.docker_runtime import IMAGE
    output=path/'workflow'
    backend=spec['backend'] or str(Path(sys.executable).parent/'peanalyzer-crispresso')
    args=dict(mode='run',samples=source/'samples.csv',targets=source/'targets.csv',config=source/'config.yaml',
              r1=source/'raw_R1.fastq.gz',r2=source/'raw_R2.fastq.gz',analysis_r1_trim_5p=8,
              analysis_r2_trim_5p=8,runtime_digest=IMAGE,crispresso=backend,output=output)
    if legacy:
        args.update(analysis_profile=spec['policy'])
    else:
        args.update(policy=spec['policy'],workers=spec['workers'],cache=spec['cache'])
    start=datetime.now(timezone.utc).isoformat()
    cpu=time.process_time()
    t=time.monotonic()
    execute_workflow(**args)
    wall=time.monotonic()-t
    excel=None
    if spec['category']=='B' and spec['name']!='legacy-cli':
        from peanalyzer.gui.workspace import WorkspaceStore
        from peanalyzer.gui.summary_workbook import verify_summary
        from peanalyzer.workflow_models import Plan
        before=time.monotonic()
        view=WorkspaceStore([]).register_completed('Synthetic',output,finalize=True)
        excel=time.monotonic()-before
        verify_summary(output,view,Plan.model_validate_json((output/'workflow/plan.json').read_text()))
    usage=dict(cpu_seconds=time.process_time()-cpu,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    result=identity(output,expected_counts(read(source/'truth.json')))
    if inventory(source)!=spec['inputs']:
        raise ValueError('Input mutation')
    perf=read(output/'performance.json') if not legacy else {}
    perf.pop('session_id',None)
    result.update(start=start,version=__version__,package_code_sha256=software_identity().package_code_sha256,
                  image=IMAGE,backend_version=read(output/'workflow/plan.json')['backend_identity']['version'],
                  wall_seconds=wall,excel_seconds=excel,total_seconds=wall+(excel or 0),
                  usage=usage,performance=perf,**spec)
    save(path/'benchmark.json',result)


def configurations(args):
    legacy=args.legacy_python is not None or __version__=='1.1.1'
    if legacy:
        if args.category=='A':
            yield 'legacy-advanced',True,'advanced',1,False
        else:
            yield 'legacy-cli',True,'advanced',1,False
            yield 'legacy-gui',True,'standard',1,False
    if __version__=='1.1.1':
        return
    if args.category=='A':
        for w in args.workers:
            for cache in ([True,False] if args.cache=='both' else [args.cache=='on']):
                yield f'strict-w{w}-cache{int(cache)}',False,dict(mode='strict'),w,cache
    else:
        for mode,w in [('standard',2),('direct',2),('no-exact',2),('standard',4),('standard',8),('strict',2)]:
            policy=dict(mode='standard',exact=False) if mode=='no-exact' else dict(mode=mode)
            yield f'{mode}-w{w}',False,policy,w,True


def summary(rows):
    groups=defaultdict(list)
    for row in rows:
        groups[row['name']].append(row['total_seconds'])
    result={}
    for name,times in groups.items():
        median=statistics.median(times)
        result[name]=dict(seconds=times,median=median,minimum=min(times),maximum=max(times),
            ratios={k:statistics.median(v)/median for k,v in groups.items() if k.startswith('legacy')})
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path)
    p.add_argument('--samples',type=int,default=16,choices=range(1,101),metavar='1..100')
    p.add_argument('--copies',type=int,choices=(1,2),default=2)
    p.add_argument('--workers',nargs='+',type=int,choices=(1,2,4,8),default=[1,2,4,8])
    p.add_argument('--cache',choices=('on','off','both'),default='both')
    p.add_argument('--repeats',type=int,default=3)
    p.add_argument('--category',choices=('A','B'),default='A')
    p.add_argument('--backend',help='Optional absolute executable in the active environment')
    p.add_argument('--legacy-python',type=Path,help='Separate 1.1.1 venv Python for interleaved trials')
    p.add_argument('--baseline',type=Path,help='Verified single equivalent v1.1.1 workflow for A')
    p.add_argument('--trial',action='store_true',help=argparse.SUPPRESS)
    args=p.parse_args()
    if args.trial:
        trial(args.directory)
        return
    if args.repeats<1 or len(set(args.workers))!=len(args.workers):
        p.error('Use positive repeats and distinct worker counts')
    if args.baseline and args.category!='A':
        p.error('Use --legacy-python for B')
    args.directory.mkdir(parents=True,exist_ok=True)
    base=Path(tempfile.mkdtemp(dir=args.directory.absolute(),prefix='JADE-'+args.category+'-'))
    print('Run directory',base,flush=True)
    source=base/'inputs'
    fixture(source,samples=args.samples,copies=args.copies)
    inputs=inventory(source)
    rows=[]
    expected=None
    if args.baseline:
        plan=read(args.baseline/'workflow/plan.json')
        if (plan['software_identity']['pipeline_version']!='1.1.1'
                or plan['normalized_options'].get('analysis_profile','advanced')!='advanced'
                or any(inputs[file]!=plan['inputs'][key]['sha256'] for key,file in
                       [('r1','raw_R1.fastq.gz'),('r2','raw_R2.fastq.gz'),('samples','samples.csv'),
                        ('targets','targets.csv'),('config','config.yaml')])):
            raise ValueError('Baseline scope or files differ')
        expected=identity(args.baseline,expected_counts(read(source/'truth.json')))
    configs=list(configurations(args))
    for i in range(args.repeats):
        offset=i%len(configs)
        ordered=configs[offset:]+configs[:offset]
        for name,legacy,policy,workers,cache in ordered:
            path=base/f'{i+1:02}-{name}'
            path.mkdir()
            spec=dict(name=name,category=args.category,legacy=legacy,policy=policy,workers=workers,
                      cache=cache,inputs=inputs,backend=args.backend,samples=args.samples,copies=args.copies)
            save(path/'spec.json',spec)
            exe=args.legacy_python if legacy and args.legacy_python else sys.executable
            env=dict(os.environ)
            env.pop('PYTHONPATH',None)
            command=[str(exe),str(Path(__file__).absolute()),str(path),'--trial']
            code=subprocess.run(command,env=env).returncode
            save(path/'exit.json',dict(exit_code=code))
            if code:
                raise SystemExit(code)
            row=read(path/'benchmark.json')
            expected=expected or row
            keys=('science','alleles','native') if args.category=='A' else ('native',)
            if any(row[k]!=expected[k] for k in keys):
                raise ValueError('Scientific comparison failed: '+name)
            if any(other['name']==name and (other['science'],other['alleles'])!=(row['science'],row['alleles']) for other in rows):
                raise ValueError('Repeat mismatch: '+name)
            rows.append(row)
            print(name,row['total_seconds'],'matched',keys,flush=True)
    save(base/'summary.json',dict(scope='Equivalent full workflow' if args.category=='A'
         else 'Default profiles including applicable Excel generation, different workloads, no GUI startup',
         results=summary(rows),trials=rows))


if __name__=='__main__':
    main()
