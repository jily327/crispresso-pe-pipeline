"""Presentation export agrees with authoritative observations; counts stay exact."""
import json
from types import SimpleNamespace
import pytest
from openpyxl import load_workbook
from peanalyzer.gui.summary_workbook import write_summary, FILENAME, HEADERS
from peanalyzer.gui.workspace import WorkspaceStore, snapshot
from peanalyzer.workflow_models import Plan
from test_m7 import case, complete


def projection(root):
    store=WorkspaceStore([(None,root)])
    return store,store.open(store.catalog()[0].registration_id),Plan.model_validate_json((root/'workflow/plan.json').read_text())


def test_all_rows_exact_and_immutable_publication(case):
    options,_=complete(case);root=options['output'];before=snapshot(root)
    store=WorkspaceStore([])
    view=store.register_completed('New analysis',root,finalize=True)
    assert snapshot(root)=={**before,FILENAME:snapshot(root)[FILENAME]}
    assert FILENAME not in store.opened[view.workspace_id].identity
    assert store.export_status(view.workspace_id)['state']=='UNCHANGED'
    assert store.get(view.workspace_id).view==view
    workbook=load_workbook(root/FILENAME)
    assert workbook.sheetnames == ['Summary', 'Definitions', 'Original CRISPResso2', 'Derived allele measurements',
                                   'Independent measurements', 'Reconciliation and QC', 'Assessment and QC', 'Biological summaries']
    assert [c.value for c in workbook['Summary'][1]]==HEADERS
    plan=Plan.model_validate_json((root/'workflow/plan.json').read_text())
    for row,sample in zip(list(workbook['Summary'].iter_rows())[1:],plan.samples):
        assert [c.value for c in row[:2]]==[sample['sample_name'],sample['barcode_id']]
        assert row[2].value == view.targets[0]
        supplement = next(r for r in workbook['Independent measurements'].iter_rows(min_row=2)
                          if r[1].value == sample['barcode_id'])
        for cells,column,metric in [(row,6,'target_crispresso_native_pe'),(supplement,3,'total_precise_pe')]:
            value=next(o for o in view.observations if o.sample_id==sample['barcode_id'] and o.metric_name==metric and o.copy_name is None)
            if value.status=='REPORTABLE':
                assert cells[column].value==pytest.approx(value.fraction)
                assert cells[column].number_format=='0.00%'
                assert [c.value for c in cells[column+1:column+3]]==[value.numerator,value.denominator]
            else:assert all(c.value is None for c in cells[column:column+3])
    assert 'NOT Modified%' in workbook['Definitions']['B5'].value
    workbook.close()
    # A later historical-style open is read-only, even within the same release.
    after=snapshot(root);store.open(store.catalog()[0].registration_id);assert snapshot(root)==after


@pytest.mark.parametrize('status',['REPORTABLE','BLOCKED','NOT_ASSESSABLE'])
def test_large_counts_zero_background_and_formula_safe_strings(tmp_path,status):
    huge=2**53+1
    source=SimpleNamespace(name='metrics/result.json',sha256='a'*64)
    def observation(sample,metric):
        return SimpleNamespace(sample_id=sample,metric_name=metric,copy_name=None,routing_conditioned=False,
            target='ALSW',status=status,numerator=str(huge) if sample=='1A' else '0',denominator=str(huge+11),
            fraction=huge/(huge+11) if sample=='1A' else 0.0,source=source)
    view=SimpleNamespace(mode='precise_edit',targets=['ALSW'],label='Example',snapshot_id='b'*64,
        observations=[observation(s,m) for s in ['1A','2A'] for m in ['target_crispresso_native_pe','total_precise_pe']])
    plan=SimpleNamespace(samples=[{'sample_name':'=HYPERLINK("bad")','barcode_id':'1A'},{'sample_name':'EV','barcode_id':'2A'}])
    write_summary(tmp_path,view,plan)
    book=load_workbook(tmp_path/FILENAME);sheet=book['Summary']
    assert sheet['A2'].data_type=='s'
    if status=='REPORTABLE':
        assert (sheet['H2'].value, sheet['I2'].value)==(str(huge), str(huge+11))
        assert sheet['G3'].value==0
        assert (sheet['H3'].value,sheet['I3'].value)==('0',str(huge+11))
    else:assert sheet['G2'].value is sheet['H3'].value is None
    book.close()


def test_atomic_failure_leaves_no_final_or_temp(case,monkeypatch):
    options,_=complete(case);root=options['output'];_,view,plan=projection(root)
    def fail(*args):raise OSError('disk full')
    monkeypatch.setattr('openpyxl.workbook.workbook.Workbook.save',fail)
    with pytest.raises(OSError):write_summary(root,view,plan)
    assert not (root/FILENAME).exists()
    assert not list(root.glob('.peanalyzer-summary-*'))


def test_existing_destination_never_overwritten(case):
    options,_=complete(case);root=options['output'];_,view,plan=projection(root)
    p=root/FILENAME;p.write_bytes(b'foreign')
    with pytest.raises(ValueError):write_summary(root,view,plan)
    assert p.read_bytes()==b'foreign'


def test_original_csv_order_and_existing_summary_validation(case):
    options,_=case
    path=options['samples'];lines=path.read_text().splitlines()
    path.write_text('\n'.join([lines[0],*reversed(lines[1:])])+'\n')
    options,_=complete(case);root=options['output']
    store=WorkspaceStore([]);view=store.register_completed('New',root,finalize=True)
    book=load_workbook(root/FILENAME)
    assert book['Summary']['B2'].value=='bc002'
    book['Summary']['D2']='fabricated'
    book.save(root/FILENAME);book.close()
    other=WorkspaceStore([]);reopened=other.register_completed('New',root,finalize=True)
    assert other.export_status(reopened.workspace_id)['state']=='UNVERIFIED'
    assert other.get(reopened.workspace_id).view.verified


def test_coverage_status_and_format_integrity(tmp_path):
    from peanalyzer.gui.summary_workbook import verify_summary
    sample = dict(barcode_id='A', sample_name='Study', treatment='Mock')
    plan = SimpleNamespace(samples=[sample])
    common = dict(sample_id='A', target='T', copy_name=None, routing_conditioned=False,
                  population_scope='target_all_prepared', source=SimpleNamespace(name='result.json', sha256='a'*64),
                  evidence=[SimpleNamespace(name='population_input_reads', value='5000')])
    native = SimpleNamespace(**common, metric_name='target_crispresso_native_pe', status='BLOCKED',
                             numerator=None, denominator=None, fraction=None, reasons=['NATIVE_GATE'])
    exact = SimpleNamespace(**common, metric_name='total_precise_pe', status='REPORTABLE',
                            numerator='1', denominator='3', fraction=1/3, reasons=[])
    view = SimpleNamespace(mode='precise_edit', analysis_profile='advanced', targets=['T'],
                           observations=[exact, native], snapshot_id='b'*64)
    write_summary(tmp_path, view, plan)
    verify_summary(tmp_path, view, plan)
    path = tmp_path/FILENAME
    book = load_workbook(path)
    row = list(book['Summary'].values)[1]
    assert row[6:10] == (None, None, None, 'BLOCKED') and 'NATIVE_GATE' in row[10]
    supplement = list(book['Independent measurements'].values)[1]
    assert supplement[3:10] == (pytest.approx(1/3), '1', '3', '5000', pytest.approx(3/5000), '4997', 'REPORTABLE')
    for sheet, coord, field, changed in [('Summary','C2','value','unrelated'), ('Summary','G2','value',0),
            ('Definitions','B4','value','different target'), ('Independent measurements','F2','value','30'),
            ('Independent measurements','D2','number_format','0.00')]:
        cell = book[sheet][coord]
        old = getattr(cell, field)
        setattr(cell, field, changed)
        book.save(path)
        with pytest.raises(ValueError):
            verify_summary(tmp_path, view, plan)
        setattr(cell, field, old)
    book.close()


@pytest.mark.parametrize('profile', ['standard', 'advanced'])
def test_nuclease_primary_is_combined_only(tmp_path, profile):
    from peanalyzer.gui.summary_workbook import verify_summary
    plan = SimpleNamespace(samples=[dict(barcode_id='B', sample_name='Plant 2', treatment='A')])
    def observation(name, count, copy=None):
        return SimpleNamespace(metric_name=name, sample_id='B', target='T', copy_name=copy, routing_conditioned=bool(copy),
            population_id='combined' if not copy else copy, population_scope='target_all_prepared' if not copy else 'confident_copy',
            numerator=str(count), denominator='22', fraction=count/22, status='REPORTABLE', reasons=[],
            source=SimpleNamespace(name='result.json', sha256='a'*64), definition='stored')
    rows = [observation('indel_fraction',10), observation('insertion_containing_fraction',5),
            observation('deletion_containing_fraction',7), observation('insertion_and_deletion_containing_fraction',2)]
    if profile == 'advanced':
        rows.append(observation('indel_fraction',1,'copy1'))
    view = SimpleNamespace(mode='indel_nuclease', analysis_profile=profile, targets=['T'], observations=rows,
                           snapshot_id='b'*64)
    write_summary(tmp_path, view, plan)
    verify_summary(tmp_path, view, plan)
    book = load_workbook(tmp_path/FILENAME)
    assert book.sheetnames[:2] == ['Summary','Definitions']
    sheet = book['Summary']
    assert sheet.max_row == 2 and sheet['G2'].number_format == '0.00%'
    row = list(sheet.values)[1]
    assert row[:4] == ('Plant 2','B','T','A') and row[5:9] == (profile,pytest.approx(10/22),'10','22')
    assert row[14:17] == pytest.approx((5/22,7/22,2/22))
    assert 'Do not add' in row[-1]
    book.close()
