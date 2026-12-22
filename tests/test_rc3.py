"""RC3 completion boundaries. Exercise the actual supervisor, runner and export paths."""
import hashlib
import json
from pathlib import Path
import sys
import time

from openpyxl import Workbook, load_workbook
import pytest

import m11b_helpers
from m11b_helpers import application, reviewed, wait_for
from m7_fixtures import fixture
from test_m11c_process import worker_fixture, fake_core, until
from peanalyzer.cli import main
from peanalyzer.gui.execution import RuntimeSettings
from peanalyzer.gui.process_safety import process_identity, lease_busy
from peanalyzer.gui.summary_workbook import JADE, export_completed
from peanalyzer.workflow import verify_workflow_output


def backend(root):
    # A separate Python process for each invocation. A second TERM cannot
    # truncate the six-second interval, even if the scheduler cancels too.
    evidence=Path(__file__).resolve().parents[1]/'docs/validation/m312/comparators/m31/copy1'
    exe=root/'fixture-core'
    exe.write_text(f'''#!{sys.executable}
import os,signal,sys,time
from pathlib import Path
if '--version' in sys.argv:
    print('CRISPResso 2.3.4')
    sys.exit(0)
root=Path(__file__).parent
if (root/'delay').exists():
    tag=str(os.getpid())
    def drain(*args):
        signal.signal(signal.SIGTERM,signal.SIG_IGN)
        start=time.monotonic()
        time.sleep(6)
        (root/('drained-'+tag)).write_text(str(time.monotonic()-start))
        sys.exit(15)
    signal.signal(signal.SIGTERM,drain)
    (root/('ready-'+tag)).touch()
    while True:time.sleep(.05)
# Replay the repository's offline comparator fixture. Fail copy runs only.
if 'unrouted' not in sys.argv:
    sys.exit(9)
import json,shutil,zipfile
source=Path({str(evidence)!r})
child=Path('output/CRISPResso_on_unrouted')
child.mkdir(parents=True)
for name in ('CRISPResso2_info.json','CRISPResso_mapping_statistics.txt','CRISPResso_quantification_of_editing_frequency.txt'):
    shutil.copyfile(source/name,child/name)
running=json.loads((child/'CRISPResso2_info.json').read_text())['running_info']
with zipfile.ZipFile(child/running['allele_frequency_table_zip_filename'],'w') as z:
    z.write(source/'alleles.txt',running['allele_frequency_table_filename'])
''')
    exe.chmod(0o755)
    return exe


def submit(client,content):
    response=client.post('/api/v1/jobs',json=reviewed(client,content))
    assert response.status_code==200,response.text
    return response.json()['job_id']


def test_two_running_backends_unwind_and_gui_recovery(tmp_path,monkeypatch):
    monkeypatch.setattr(m11b_helpers,'fixture',lambda root,**kw:fixture(root,samples=2,copies=1,reads=125))
    app,c,content,_,out=application(tmp_path,runtime=RuntimeSettings(crispresso=str(backend(tmp_path))))
    content.qc_mode='direct'
    content.workers=2
    root=out/'analysis'
    delay=tmp_path/'delay'
    delay.touch()
    try:
        key=submit(c,content)
        until(lambda:len(list(tmp_path.glob('ready-*')))==2,timeout=40)
        pids=[int(p.name.split('-')[1]) for p in tmp_path.glob('ready-*')]
        assert all(process_identity(pid) for pid in pids)
        kept=root/'analysis/analysis_manifest.json'
        saved=kept.read_bytes(),kept.stat().st_mtime_ns
        assert c.post(f'/api/v1/jobs/{key}/cancel',json={}).status_code==200
        job=wait_for(c,key)
        assert job['state']=='CANCELLED',job
        assert not (out/'.analysis.m7-lock').exists()
        assert all(float((tmp_path/f'drained-{pid}').read_text())>=5.9 for pid in pids)
        assert not any(process_identity(pid) for pid in pids) and not lease_busy()
        assert (root/'performance.json').exists() and not (root/'workflow_manifest.json').exists()
        delay.unlink()
        book=Workbook()
        book.active['A1']='Keep this note'
        book.save(root/JADE)
        before=(root/JADE).read_bytes()
        view=c.post(f'/api/v1/jobs/{key}/recovery',json={}).json()
        assert view['classification']=='RESUMABLE' and view['executable'],view
        result=c.post(f"/api/v1/recovery/{view['recovery_id']}/execute",json={
            'revision':view['revision'],'recovery_plan_sha256':view['recovery_plan_sha256'],'confirmed':True})
        assert result.status_code==200,result.text
        resumed=wait_for(c,result.json()['job_id'])
        assert resumed['state']=='COMPLETED',resumed
        assert saved==(kept.read_bytes(),kept.stat().st_mtime_ns)
        assert app.state.store.export_status(resumed['workspace_id'])['state']=='UNCHANGED'
        assert next(root.glob('JADE_Summary.superseded-*.xlsx')).read_bytes()==before
        assert export_completed(root)==JADE
        assert load_workbook(root/JADE).active['B2'].value=='bc001'
        assert load_workbook(root/JADE).active['G2'].value==pytest.approx(30/105)
        assert not (out/'.analysis.m7-lock').exists()
    finally:
        app.state.jobs.close()


def test_detached_orphan_keeps_five_second_deadline(tmp_path,monkeypatch):
    app,c,content,_,out=application(tmp_path,runtime=RuntimeSettings(crispresso=str(fake_core(tmp_path))))
    script=worker_fixture(tmp_path)
    monkeypatch.setattr('peanalyzer.gui.jobs.worker_command',lambda fd:[sys.executable,str(script),'--events-fd',str(fd)])
    try:
        key=submit(c,content)
        until(lambda:(out/'detached-pid').exists())
        orphan=int((out/'detached-pid').read_text())
        start=time.monotonic()
        c.post(f'/api/v1/jobs/{key}/cancel',json={})
        assert wait_for(c,key,timeout=15)['state']=='CANCELLED'
        assert 4.8<=time.monotonic()-start<15
        assert not process_identity(orphan) and not lease_busy()
    finally:
        app.state.jobs.close()


@pytest.fixture
def cli_run(tmp_path,capsys):
    options=fixture(tmp_path/'inputs',samples=1,copies=1,reads=125)
    root=options['output']
    args=['run','--crispresso',str(backend(tmp_path)),'--runtime-digest',options['runtime_digest'],
          '--analysis-r1-trim-5p','8','--analysis-r2-trim-5p','8']
    for key in ('samples','targets','config','r1','r2','output'):
        args.extend(['--'+key,str(options[key])])
    def invoke(*extra):
        assert main(args+list(extra))==0
        result=capsys.readouterr()
        return json.loads(result.out),result.err
    return root,invoke


def edited(root):
    b=load_workbook(root/JADE)
    b.active['G2']=.99
    b.active['K2']='Private note'
    b.save(root/JADE)
    return hashlib.sha256((root/JADE).read_bytes()).hexdigest()


def test_noop_resume_archives_snapshot_and_archives_are_portable(cli_run,tmp_path):
    root,run=cli_run
    run('--qc-mode','direct')
    old=(root/JADE).read_bytes()
    stamp=(root/JADE).stat().st_ino
    assert export_completed(root)==JADE and (root/JADE).stat().st_ino==stamp
    data,_=run('--resume')
    assert data['reporting']['status']=='PASS'
    archive,=root.glob('JADE_Summary.superseded-*.xlsx')
    assert archive.read_bytes()==old
    archive.rename(tmp_path/'removed.xlsx')
    assert main(['export-excel','--output',str(root)])==0


def test_forced_metrics_replaces_wrong_value_preserving_edited_bytes(cli_run,capsys):
    root,run=cli_run
    run('--qc-mode','direct')
    before=edited(root)
    with pytest.raises(SystemExit):
        main(['export-excel','--output',str(root)])
    capsys.readouterr()
    assert hashlib.sha256((root/JADE).read_bytes()).hexdigest()==before
    data,_=run('--resume','--force','metrics')
    assert data['reporting']['status']=='PASS'
    archive,=root.glob('JADE_Summary.superseded-*.xlsx')
    assert hashlib.sha256(archive.read_bytes()).hexdigest()==before
    m=json.loads((root/'metrics/bc001/T1/result.json').read_text())['target_metrics']['target_crispresso_native_pe']
    sheet=load_workbook(root/JADE).active
    assert (sheet['H2'].value,sheet['I2'].value)==(m['numerator'],m['denominator'])
    assert m['status']=='REPORTABLE' and sheet['G2'].value==pytest.approx(30/105)
    assert export_completed(root)==JADE


@pytest.mark.parametrize('failure',['write','verify','locked'])
def test_excel_failure_after_success_preserves_workbook(cli_run,monkeypatch,failure):
    from peanalyzer.gui import summary_workbook
    root,run=cli_run
    run('--qc-mode','direct')
    before=edited(root)
    def unavailable(*args,**kwargs):
        if failure=='verify':
            raise RuntimeError('unexpected verification failure')
        raise PermissionError('cannot write')
    if failure=='locked':
        (root/('~$'+JADE)).touch()
    else:
        monkeypatch.setattr(summary_workbook,failure+'_summary',unavailable)
    data,err=run('--resume')
    assert 'may be outdated or unavailable' in err
    assert data['reporting']['status']=='FAILED'
    assert json.loads((root/'jade-reporting.json').read_text())['status']=='FAILED'
    assert hashlib.sha256((root/JADE).read_bytes()).hexdigest()==before
    assert not list(root.glob('*.superseded-*.xlsx'))
    verify_workflow_output(root)


@pytest.mark.parametrize('mode',['direct','standard'])
def test_completed_backend_failures_are_explicit(cli_run,mode):
    root,run=cli_run
    data,err=run('--qc-mode',mode,'--chromosome')
    assert 'completed with warnings' in err.lower()
    report=data['partial_backend_failures']
    assert report['affected_samples']==report['total_samples']==1
    assert {item['reference'] for item in report['failures']}=={'copy1'}
    assert 'bc001' in err and 'copy1' in err and 'BACKEND_EXECUTION_FAILED' in err
    book=load_workbook(root/JADE)
    assert (book.active['H2'].value,book.active['I2'].value)==(30,105)
    assert book.active['G2'].value==pytest.approx(30/105)
    assert 'BACKEND_EXECUTION_FAILED' in book.active['K2'].value
    assert any(row[4]=='FAILED' and 'BACKEND_EXECUTION_FAILED' in str(row[5]) for row in book['QC'].values)
    verify_workflow_output(root)


def test_gui_partial_failure_and_export_warning_are_independent(tmp_path,monkeypatch):
    monkeypatch.setattr(m11b_helpers,'fixture',lambda root,**kw:fixture(root,samples=1,copies=1,reads=125))
    app,c,content,_,out=application(tmp_path,runtime=RuntimeSettings(crispresso=str(backend(tmp_path))))
    content.qc_mode='standard'
    def locked(*args,**kwargs):
        raise PermissionError('cannot publish workbook')
    monkeypatch.setattr('peanalyzer.gui.summary_workbook.write_summary',locked)
    try:
        job=wait_for(c,submit(c,content))
        assert job['state']=='COMPLETED',job
        status=app.state.store.export_status(job['workspace_id'])
        assert status['state']=='MISSING' and 'may be outdated or unavailable' in status['warning']
        failure,=job['partial_backend_failures']['failures']
        assert (failure['sample_id'],failure['run_id'])==('bc001','copies/copy1')
        view=c.get('/api/v1/workspaces/'+job['workspace_id']).json()
        fields={f['name']:f['value'] for f in view['provenance']}
        assert json.loads(fields['partial_backend_failures'])==job['partial_backend_failures']
        assert json.loads((out/'analysis/jade-reporting.json').read_text())['status']=='FAILED'
    finally:
        app.state.jobs.close()


def test_matching_export_and_archive_collision(cli_run,tmp_path,monkeypatch):
    from datetime import datetime
    from peanalyzer.gui import summary_workbook
    from peanalyzer.gui.export_integrity import is_presentation_file
    class Fixed(datetime):
        @classmethod
        def now(cls,tz):
            return cls(2026,1,2,3,4,5,tzinfo=tz)
    monkeypatch.setattr(summary_workbook,'datetime',Fixed)
    root,run=cli_run
    result,err=run('--qc-mode','direct')
    assert not err and 'partial_backend_failures' not in result
    inode=(root/JADE).stat().st_ino
    export_completed(root,after_run=True)
    assert inode==(root/JADE).stat().st_ino
    assert not list(root.glob('*.superseded-*.xlsx'))
    first=root/'JADE_Summary.superseded-20260102T030405Z.xlsx'
    first.write_bytes(b'previous archive')
    edited(root)
    old=(root/JADE).read_bytes()
    assert run('--resume')[0]['reporting']['status']=='PASS'
    second=first.with_name(first.stem+'-1.xlsx')
    assert first.read_bytes()==b'previous archive' and second.read_bytes()==old
    assert not is_presentation_file('workflow/'+first.name)
    assert not is_presentation_file(first.name+'.json')
    second.unlink()
    assert export_completed(root)==JADE
    first.unlink()
    first.symlink_to(tmp_path/'elsewhere')
    with pytest.raises(ValueError,match='symlink'):
        export_completed(root,after_run=True)


def test_only_failed_execution_contributes_and_samples_are_distinct():
    from types import SimpleNamespace as Row
    from peanalyzer.gui.measurement_catalog import backend_notice
    samples=[dict(barcode_id='A',sample_name='one'),dict(barcode_id='B',sample_name='two')]
    def record(execution,reason,ref):
        return Row(execution=execution,sample_id='A',target='target',run_id='comparator/'+ref,
                   evidence=[Row(name='copy',value=ref),Row(name='reasons',value=json.dumps([reason]))])
    runs=[record('NOT_RUN','REFERENCE_INCOMPATIBLE','x'),record('NOT_RUN','EXACT_PE_NOT_REQUESTED','y'),
          record('COMPLETED','ZERO_DENOMINATOR','a'),record('COMPLETED','LOW_DEPTH','b'),
          record('COMPLETED','BLOCKED','c')]
    assert backend_notice(samples,runs) is None
    notice=backend_notice(samples,runs+[record('FAILED','COMMAND_FAILED',x) for x in ('p','q')])
    assert notice.total_samples==2 and notice.affected_samples==1
    assert [f.reference for f in notice.failures]==['p','q']
    assert all(f.reason_codes==['BACKEND_EXECUTION_FAILED','COMMAND_FAILED'] for f in notice.failures)
