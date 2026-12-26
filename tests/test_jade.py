"""JADE contracts using synthetic metadata, offline science and independent projections."""
import json
from types import SimpleNamespace

from openpyxl import load_workbook
import pytest
from pydantic import ValidationError

from peanalyzer import workflow as w
from peanalyzer.gui.jade_tables import individual
from peanalyzer.gui.summary_workbook import export_completed, JADE
from peanalyzer.gui.variation import classify
from peanalyzer.performance import Invocation, cached_geometry, capacity, publish
from peanalyzer.policy import Policy
from test_m7 import case
from test_m7_integration import science


def test_policy_surface():
    targets = [SimpleNamespace(analysis_mode='precise_edit')]
    for mode,profile in [('direct','standard'),('standard','advanced'),('strict','advanced')]:
        chosen,options=Policy(mode=mode).resolve(targets)
        assert chosen==profile
        assert options['chromosome']==options['exact']==(mode!='direct')
    assert Policy().mode=='standard'
    assert Policy(mode='direct',exact=True).resolve(targets)[1]['chromosome'] is False
    with pytest.raises(ValidationError):
        Policy(fastq_integrity=False)
    with pytest.raises(ValidationError):
        Policy(mode='strict',exact=False)


def test_geometry_isolation():
    invocation=Invocation(2, True)
    try:
        def compute():
            return dict(edits=[1])
        first=cached_geometry([],{},compute)
        first['edits'].clear()
        assert cached_geometry([],{},compute)=={'edits':[1]}
        assert invocation.hits==1
        with pytest.raises(ZeroDivisionError):
            cached_geometry([],{'reference_only':True},lambda:1/0)
        assert cached_geometry([],{'reference_only':True},compute)=={'edits':[1]}
    finally:
        invocation.finish()


def test_worker_limits(monkeypatch):
    monkeypatch.setattr('os.sched_getaffinity',lambda pid:{0})
    assert capacity(8)[0]==1 and 'CPU quota' in capacity(8)[1]
    monkeypatch.setattr('os.sysconf',lambda key:1)
    monkeypatch.setattr('pathlib.Path.read_text',lambda p: '')
    assert 'memory budget' in capacity(4)[1]
    with pytest.raises(ValueError):
        capacity(3)


def test_ordered_commit_and_failure():
    seen=[]
    invocation=Invocation(2,True)
    nodes=[SimpleNamespace(stage_id=str(i)) for i in range(3)]
    def work(n):
        publish(lambda:seen.append(n.stage_id))
        if n==nodes[1]:
            raise ValueError('sample failed')
    try:
        invocation.schedule(nodes,work,lambda *args:None)
        invocation.receive(nodes[0])
        with pytest.raises(ValueError):
            invocation.receive(nodes[1])
        invocation.receive(nodes[2])
        assert seen==['0','2']
    finally:
        invocation.finish()


@pytest.mark.parametrize('query,peers,expected',[
    ('ACT',['ACT'],'Consistent with known reference variation'),
    ('AGG',['ACT'],'Not explained by provided references'),
    ('ACT',['ACT','ACT'],'Ambiguous'),
    ('ACN',['ACT'],'Not assessable')])
def test_variation(query,peers,expected):
    assert classify(query,'ACC',peers)==expected


def anchor(name,n,d,status='COMPLETED'):
    for key,ref,value in [('Reads_aligned','Prime-edited',n),('Unmodified','Prime-edited',n),('aligned_reads',None,d)]:
        yield SimpleNamespace(native_execution_id='comparator/'+name,sample_id='s',target='t',
            population='all_prepared_pairs',execution_status=status,extraction_status='PASS',recount_status='PASS',
            runtime_identity_status='VERIFIED',measurement=key,reference=ref,integer_count=value,reasons=['ANCHOR_DEPENDENT_RESULT'])


def test_discordant_individual_results_no_pooling():
    rows=list(individual([*anchor('chr01',0,1317),*anchor('chr11',1,1318),
                          *anchor('missing',0,0,'NOT_RUN'),*anchor('zero',0,0),*anchor('error',2,3,'FAILED')]))
    assert [r[6] for r in rows]==[0.,1/1318,None,None,None]
    assert [r[3] for r in rows]==['WARNING','WARNING','FAILED','NOT_RUN','NOT_ASSESSABLE']


def test_offline_parallel_equivalence_and_workbook(case,tmp_path):
    options,_=case
    baseline=None
    from itertools import product
    for workers,cache in product((1,2,4,8), (True,False)):
        root=tmp_path/f'run-{workers}-{cache}'
        report=w.execute_workflow(**dict(options,output=root),policy={},workers=workers,cache=cache)
        assert len(report['executed_stages'])==len(set(report['executed_stages']))
        w.verify_workflow_output(root)
        sample=science(root)
        sample.pop('figures')
        if baseline is None:
            baseline=sample
        assert sample==baseline
        perf=json.loads((root/'performance.json').read_text())
        assert perf['requested_workers']==workers
        assert perf['geometry_cache']['enabled']==cache
        routing_cache = perf['routing_alignment_cache']
        assert routing_cache['enabled'] == cache
        assert (routing_cache['misses'] > 0) == cache
        assert (perf['record_verification']['prepared_reused'] > 0) == cache
        assert not root.with_name('.'+root.name+'.m7-lock').exists()
    assert export_completed(root)==JADE
    book=load_workbook(root/JADE)
    assert book.active.title=='Summary'
    assert book['Summary']['F2'].value=='Standard'
    book['Summary']['A2']='edited'
    book.save(root/JADE)
    saved=(root/JADE).read_bytes()
    with pytest.raises(ValueError):
        export_completed(root)
    assert (root/JADE).read_bytes()==saved


def test_legacy_advanced_matches_strict_offline(case,tmp_path):
    options,_ = case
    outputs = []
    for name,profile in [('legacy',dict(analysis_profile='advanced')),('strict',dict(policy={'mode':'strict'}))]:
        root = tmp_path/name
        w.execute_workflow(**dict(options,output=root),**profile)
        w.verify_workflow_output(root)
        snapshot = science(root)
        snapshot.pop('figures')
        outputs.append(snapshot)
    assert outputs[0] == outputs[1]


def test_probe_remains_version_checked(monkeypatch):
    from peanalyzer.backend import pooled
    seen = []
    def run(argv, **kwargs):
        seen.append(kwargs['timeout'])
        return SimpleNamespace(stdout='CRISPResso 2.3.4',stderr='',returncode=0)
    monkeypatch.setattr(pooled.shutil,'which',lambda command: '/opt/test/'+command)
    monkeypatch.setattr(pooled.subprocess,'run',run)
    for command in ('CRISPResso','peanalyzer-crispresso'):
        assert pooled.resolve_executable(command).version == '2.3.4'
    assert seen==[60,240]
    with pytest.raises(pooled.BackendError,match='required 2.3.5'):
        pooled.resolve_executable('peanalyzer-crispresso',required_version='2.3.5')


def test_early_clock_includes_setup():
    import time
    profile = Invocation(1,False,clock_start=(time.monotonic()-5,time.process_time())).finish()
    assert 5 <= profile['setup_seconds'] <= profile['wall_seconds']


def test_excel_count_precision():
    from peanalyzer.gui.jade_tables import count_cell
    assert count_cell('0') == 0
    assert count_cell(None) is None
    assert count_cell('9007199254740993') == '9007199254740993'
    assert count_cell(9007199254740993) == '9007199254740993'
