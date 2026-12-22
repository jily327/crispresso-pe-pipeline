"""JADE RC2. Archived Core material, offline executor and policy contracts."""
from itertools import product
import json
from pathlib import Path

import pytest
from openpyxl import load_workbook

from m11b_helpers import application
from test_m4 import archive, collect
from test_m7 import case
from peanalyzer import workflow as w
from peanalyzer.gui.setup_validation import compile_draft
from peanalyzer.gui.summary_workbook import export_completed
from peanalyzer.policy import Policy


def test_archived_exact_call_scope(archive, monkeypatch):
    from peanalyzer.metrics import production
    from peanalyzer.backend import metrics
    expected = collect(archive)
    assert expected.target_metrics.total_precise_pe.numerator == 20
    assert expected.target_metrics.total_precise_pe.denominator == 55
    hits = []
    def forbidden(*args, **kwargs):
        hits.append(True)
        pytest.fail('Disabled Exact computation ran')
    for name in ('population_observability','aligned_products','aligned_evidence','prepared_products','prepared_evidence'):
        monkeypatch.setattr(production,name,forbidden)
    monkeypatch.setattr(metrics,'exact_haplotypes',forbidden)
    r=collect(archive,exact_requested=False)
    assert not hits
    assert r.target_metrics.target_crispresso_native_pe == expected.target_metrics.target_crispresso_native_pe
    assert r.target_metrics.total_precise_pe.status == 'NOT_RUN'
    for key,c in r.copies.items():
        assert c.native==expected.copies[key].native
        assert c.precise.status=='NOT_RUN' and c.precise.products is None
        assert c.precise.denominator is None and c.precise.numerator is None


@pytest.mark.parametrize('mode,copies,exact',[
    *product(('direct','standard'), (False,True), (False,True)),('strict',True,True)])
def test_policy_preview_plan_archive_and_excel(case,tmp_path,archive,mode,copies,exact):
    opts,_=case
    app,_,content,_,_=application(tmp_path/'gui')
    content=content.model_copy(update=dict(qc_mode=mode,chromosome=copies,exact=exact))
    validation=compile_draft(content,0,app.state.drafts.references,[])
    assert validation.status=='VALID',validation.issues
    compiled=validation._compiled['science']['jade']
    assert compiled==json.loads(next(f.value for f in validation.preview.configuration if f.name=='jade'))
    policy=dict(mode=mode,chromosome=copies,exact=exact)
    plan=w.build_workflow_plan(**opts,policy=policy)
    assert compiled==plan.normalized_options['jade']
    assert validation.preview.analysis_profile==plan.normalized_options.get('analysis_profile','advanced')
    assert compiled['mode']==mode and compiled['chromosome']==copies and compiled['exact']==exact
    r=collect(archive,exact_requested=exact,chromosome_requested=copies,
              analysis_profile=validation.preview.analysis_profile)
    native=r.target_metrics.target_crispresso_native_pe
    assert (native.numerator,native.denominator)==(30,105)
    assert (r.target_metrics.total_precise_pe.status=='REPORTABLE')==exact
    assert all((c.native.status=='REPORTABLE')==copies for c in r.copies.values())
    assert all((c.precise.status=='REPORTABLE')==(copies and exact) for c in r.copies.values())
    w.execute_workflow(**opts,policy=policy,workers=2,expected_plan=plan)
    root=opts['output']
    w.verify_workflow_output(root)
    assert json.loads((root/'workflow/plan.json').read_text())['normalized_options']['jade']==compiled
    workbook=load_workbook(root/export_completed(root))
    assert workbook.active['F2'].value==mode.title()
    if not exact:
        assert workbook['Precise PE']['J2'].value=='NOT_RUN'
        assert workbook['Precise PE']['D2'].value is None
        assert not any('precise_pe' in g['metric_name'] for g in json.loads(
            (root/'statistics/result.json').read_text())['group_summaries'])


def test_background_identity_scope_and_signed_difference():
    from types import SimpleNamespace
    from peanalyzer.gui.jade_tables import difference
    p=dict(sample_role='experimental',target='T',metric_name='native',definition='def',
           population_scope='target_all_prepared',copy_name=None,routing_conditioned=False,
           policy_id=None,status='REPORTABLE',fraction=0.,numerator='0',denominator='8')
    sample=SimpleNamespace(sample_id='sample',**p)
    control=SimpleNamespace(sample_id='control',**dict(p,sample_role='biological_negative_control',
                                                     fraction=.25,numerator='2'))
    def diff(controls, window=lambda o:'W1'):
        return difference(sample,controls,'control',window)
    assert diff([control])==(-.25,None)
    assert diff([])[1]=='CONTROL_MISSING'
    assert diff([control,control])[1]=='CONTROL_AMBIGUOUS'
    assert diff([sample,control])==(-.25,None)
    assert diff([control],lambda o:o.sample_id)[1]=='CONTROL_WINDOW_MISMATCH'
    assert diff([control],lambda o:None)[1]=='CONTROL_WINDOW_MISMATCH'
    for overrides in [dict(sample_id='wrong'),dict(target='T2'),dict(definition='other'),
                      dict(population_scope='confident_copy'),dict(numerator=None),dict(denominator=0),
                      dict(sample_role='experimental'),dict(status='BLOCKED')]:
        assert diff([SimpleNamespace(**(vars(control)|overrides))])[0] is None
    assert sample.fraction==0 and control.fraction==.25


@pytest.mark.parametrize('rule,reason',[
    ('extension_policy','extension'),('consistency_policy','discordant'),
    ('ambiguity_policy','NONUNIQUE_REFERENCE_ALIGNMENT')])
def test_reference_policies(monkeypatch,rule,reason):
    from types import SimpleNamespace as NS
    from test_jade import anchor
    from peanalyzer.gui.jade_tables import reference_rows
    refs=[NS(target_name='t',copy_name=k) for k in ['chr01','chr11']]
    rows=list(anchor('chr01',0,1317))
    if reason!='extension':
        rows+=list(anchor('chr11',1,1318)) if reason=='discordant' else list(anchor('chr11',0,1317))
    monkeypatch.setattr('peanalyzer.pe_reference.native_reference',lambda t:
        NS(error='EXTENSION_UNSUPPORTED' if reason=='extension' and t.copy_name=='chr11' else None))
    plan=NS(samples=[dict(barcode_id='s')],targets=refs,normalized_options={'jade':{rule:'preserve'}})
    obs=[NS(sample_id='s',target='t',reasons=[reason],status='BLOCKED')]
    a,b=reference_rows(plan,rows,obs)
    assert a[3:7]==['WARNING',0,1317,0.]
    if reason=='extension':
        assert b[3]=='NOT_RUN' and b[-1]=='EXTENSION_UNSUPPORTED'
    if reason=='discordant':
        assert b[4:7]==[1,1318,1/1318]
    plan.normalized_options['jade'][rule]='strict'
    a,b=reference_rows(plan,rows,obs)
    assert a[3:7]==['BLOCKED',0,1317,None] and a[9]=='COMPLETED'
    assert 'WITHHELD' in a[-1]


def test_parallel_interruption_resume_and_lock(case,monkeypatch):
    from threading import Barrier
    opts,_=case
    opts=dict(opts,policy={},workers=2,cache=True)
    root=opts['output']
    original=w.run_metrics
    barrier=Barrier(2)
    def fails_once(**kwargs):
        barrier.wait(timeout=40)
        if kwargs['sample_id']=='bc002':
            raise ValueError('injected worker failure')
        return original(**kwargs)
    monkeypatch.setattr(w,'run_metrics',fails_once)
    with pytest.raises(w.WorkflowError):
        w.execute_workflow(**opts)
    assert not root.with_name('.'+root.name+'.m7-lock').exists()
    assert not (root/'workflow_manifest.json').exists()
    stored=root/'metrics/bc001/T1/result.json'
    saved=stored.read_bytes()
    assert json.loads((root/'performance.json').read_text())['status']=='FAILED'
    monkeypatch.setattr(w,'run_metrics',original)
    report=w.execute_workflow(**dict(opts,workers=1,cache=False),resume=True)
    assert 'metrics::bc001::T1' in report['reused_stages']
    assert stored.read_bytes()==saved
    w.verify_workflow_output(root)
    with pytest.raises(w.WorkflowError,match='OUTPUT_EXISTS'):
        w.execute_workflow(**opts)
    assert stored.read_bytes()==saved


def test_final_verification_failure_is_not_completed(case,monkeypatch):
    options,_=case
    def fail(*args,**kwargs):
        raise ValueError('late verification error')
    monkeypatch.setattr(w,'_verify_stages',fail)
    with pytest.raises(w.WorkflowError,match='late verification'):
        w.execute_workflow(**options,policy={},workers=2)
    root=options['output']
    assert not (root/'workflow_manifest.json').exists()
    assert json.loads((root/'performance.json').read_text())['status']=='FAILED'
    assert not root.with_name('.'+root.name+'.m7-lock').exists()


def test_sampled_docker_resources_are_not_summed_individual_peaks():
    from peanalyzer.telemetry import summary
    assert summary([])['docker_cpu_seconds'] is None
    assert summary([])['docker_peak_memory_bytes'] is None
    rec=lambda rows:dict(samples=rows,create=2,attach=4)
    s=summary([rec([[1.2,10,500],[2.1,20,100]]),rec([[1.3,20,100],[2.2,30,600]])])
    assert s['docker_peak_memory_bytes']==600
    assert s['docker_sampled_aggregate_peak_bytes']==700
    assert s['docker_cpu_seconds']==50/1e9


@pytest.mark.parametrize('size',[4,8,16])
def test_benchmark_expected_counts_and_input_identity(tmp_path,size):
    import runpy
    bench=runpy.run_path(str(Path(__file__).parents[1]/'scripts/jade_benchmark.py'))
    a,b=tmp_path/'a',tmp_path/'b'
    for folder in a,b:
        bench['fixture'](folder,samples=size)
    assert bench['inventory'](a)==bench['inventory'](b)
    counts=bench['expected_counts'](bench['read'](a/'truth.json'))
    assert len(counts)==size
    expected=[4,8,16,20] if size==4 else [2*(i%12) for i in range(1,size+1)]
    assert list(counts.values())==[(n,24) for n in expected]
    stats=bench['summary']([{'name':'legacy','total_seconds':10}]+
                           [{'name':'run','total_seconds':v} for v in (7,4,5)])
    assert stats['run']['median']==5 and stats['run']['ratios']['legacy']==2


def test_cancel_reaps_backend_process(tmp_path):
    import os,sys,time
    from peanalyzer.performance import Invocation, backend_run
    from types import SimpleNamespace
    session=Invocation(1,True)
    pid=tmp_path/'pid'
    node=SimpleNamespace(stage_kind='metrics',stage_id='metrics::test')
    def launch(_):
        backend_run([sys.executable,'-c',
            "import os,time,sys; open(sys.argv[1],'w').write(str(os.getpid())); time.sleep(60)",str(pid)])
    try:
        future=session.pool.submit(session.compute,launch,node)
        for _ in range(200):
            if pid.exists() and pid.read_text():
                break
            time.sleep(.025)
        session.stop.set()
        with pytest.raises(InterruptedError):
            future.result(timeout=15)
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid.read_text()),0)
    finally:
        session.finish()


@pytest.mark.parametrize('exact,chromosome',list(product([False,True], repeat=2)))
def test_jade_empty_control_keeps_scope(tmp_path,exact,chromosome):
    from test_empty_controls import pe_fixture,declare_controls,version_probe
    options=pe_fixture(tmp_path/'inputs',samples=2,copies=1,reads=0)
    options['crispresso']=version_probe(tmp_path/'CRISPResso')
    declare_controls(options['samples'],{'bc001','bc002'})
    w.execute_workflow(**options,workers=2,policy=dict(exact=exact,chromosome=chromosome))
    w.verify_workflow_output(options['output'])
    result=json.loads((options['output']/'metrics/bc001/T1/result.json').read_text())
    m=result['target_metrics']['total_precise_pe']
    assert m['status']==('NOT_ASSESSABLE' if exact else 'NOT_RUN')


def test_private_guard_usage_and_unavailable_metadata(tmp_path,monkeypatch):
    from peanalyzer import docker_guard as guard
    from peanalyzer.telemetry import Monitor,FD_ENV,summary
    import tempfile,sys,subprocess,os
    samples=[]
    guard.sample_rss(os.getpid(),samples)
    assert samples and samples[0][2]>0
    subprocess.run([sys.executable,'-c','pass'],check=True)
    guard.save_usage(tmp_path,samples)
    for missing in (False,True):
        with tempfile.TemporaryFile() as stream:
            monkeypatch.setenv(FD_ENV,str(stream.fileno()))
            monitor=Monitor()
            monitor.attached()
            monitor.finish(tmp_path/'missing' if missing else tmp_path)
            stream.seek(0)
            stats=summary([json.load(stream)])
            assert (stats['docker_cpu_seconds'] is None)==missing
            assert (stats['docker_peak_memory_bytes'] is None)==missing
            assert stats['docker_timed_jobs']==1
