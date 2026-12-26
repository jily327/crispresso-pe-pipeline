"""Run from an unpacked sdist with a separately installed RC2 wheel."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from zipfile import ZipFile


def verify(wheel):
    import peanalyzer
    from peanalyzer.workflow import software_identity
    package=Path(peanalyzer.__file__).resolve().parent
    if peanalyzer.__version__!='1.2.1' or not package.is_relative_to(Path(sys.prefix).resolve()):
        raise ValueError('Activate a separate installed JADE 1.2.1 environment')
    with ZipFile(wheel) as archive:
        files={name for name in archive.namelist() if name.startswith('peanalyzer/') and not name.endswith('/')}
        if 'peanalyzer/__init__.py' not in files:
            raise ValueError('Missing JADE package')
        for name in files:
            if (package.parent/name).read_bytes()!=archive.read(name):
                raise ValueError('Installed file mismatch: '+name)
        if any('peanalyzer/'+str(p.relative_to(package)) not in files for p in package.rglob('*.py')):
            raise ValueError('Unexpected Python module')
    return dict(package=str(package),wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
                software=software_identity().model_dump(mode='json'),platform=platform.platform())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('wheel',type=Path)
    p.add_argument('--legacy-python',type=Path)
    p.add_argument('--suite',choices=['offline','docker','full'],default='offline')
    opts=p.parse_args()
    here=Path(__file__).resolve().parents[1]
    dest=Path(tempfile.mkdtemp(prefix='JADE-check-',dir=Path.home()))
    print('Evidence directory',dest,flush=True)
    status=dict(start=datetime.now(timezone.utc).isoformat(),suite=opts.suite,
                steps=[],status='FAIL',docker='NOT RUN',benchmark='NOT RUN')
    python=sys.executable
    def run(*args,**settings):
        path=dest/f"step-{len(status['steps'])+1}.log"
        with path.open('x') as log:
            job=subprocess.run(args,cwd=here,stdout=log,stderr=subprocess.STDOUT,
                               env={**os.environ,**settings})
        status['steps'].append(dict(command=list(map(str,args)),exit_code=job.returncode,output=path.name))
        job.check_returncode()
    try:
        status.update(verify(opts.wheel))
        from peanalyzer.performance import capacity
        limits={}
        capacity(8,inventory=limits)
        status.update(resources=limits)
        run(python,'-m','pip','check')
        run(python,'viewer_build.py')
        run(python,'-m','pytest','-q','tests/test_rc2.py','tests/test_jade.py','tests/test_desktop_summary.py')
        if opts.suite!='offline':
            from peanalyzer.docker_runtime import Docker,IMAGE
            status.update(image=IMAGE)
            Docker().image()
            run(Path(python).parent/'peanalyzer-crispresso','--version')
            status['docker']='PASS'
            run(python,'-m','pytest','-q','tests/test_docker_runtime_integration.py',
                '-k','genuine_gui_failure_repeated_cancel_and_verified_recovery or cancel_at_backend_completion',
                PEANALYZER_DOCKER_INTEGRATION='1')
            common=[python,'scripts/jade_benchmark.py',dest]
            if opts.suite=='docker':
                run(*common,'--samples','4','--workers','2','--cache','both','--repeats','1')
            else:
                if opts.legacy_python:
                    common.extend(['--legacy-python',opts.legacy_python.absolute()])
                for category in ('A','B'):
                    run(*common,'--category',category)
            status['benchmark']='PASS'
        status['status']='PASS'
    finally:
        status['end']=datetime.now(timezone.utc).isoformat()
        (dest/'verification.json').write_text(json.dumps(status,indent=2)+'\n')


if __name__=='__main__':
    main()
