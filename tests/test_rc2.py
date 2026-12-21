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
