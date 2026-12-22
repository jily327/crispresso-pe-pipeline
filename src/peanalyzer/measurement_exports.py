"""Deterministic sample-level catalog of original, interpreted and independent measurements."""
import csv
import hashlib
import html
import io
import json
from pathlib import Path

from peanalyzer.gui.models import Source
from peanalyzer.gui.scientific_projection import site_panels
from peanalyzer.workflow_storage import WorkflowError, owned, read_json

NATIVE = 'Original CRISPResso2 2.3.4 results'
DERIVED = 'PEAnalyzer-derived CRISPResso allele measurements'
INDEPENDENT = 'Independent PEAnalyzer sequence measurements'
QC = 'Reconciliation and scientific QC'
GROUPS = (NATIVE, DERIVED, INDEPENDENT, QC)
COLUMNS = ('sample_id','target','analysis_mode','measurement_source','measurement','definition','population',
           'copy','reference','integer_count','observation','numerator','denominator','fraction','eligibility','reasons',
           'native_execution_id','execution_status','extraction_status','recount_status','runtime_identity_status','direct_parity_status',
           'source_artifact','source_sha256')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ratio(n, d):
    return n, d, n/d if n is not None and d else None


def make_document(output, result):
    output = Path(output)
    native = read_json(owned(output,'native_runs.json'))
    sources = {'result.json': digest(owned(output,'result.json')), 'native_runs.json': digest(owned(output,'native_runs.json'))}
    rows = []
    mode = getattr(result, 'analysis_mode', 'precise_edit')
    base = dict(sample_id=result.sample_id,target=result.target_id,analysis_mode=mode)
    def add(group, measurement, definition, population, *, source='result.json', copy=None, ref=None,
            status='REPORTABLE', reasons=(), count=None, observation=None, value=(None,None,None), run=None):
        run = run or {}
        n,d,f = value
        rows.append({**base,'measurement_source':group,'measurement':measurement,'definition':definition,
                     'population':population,'copy':copy,'reference':ref,'integer_count':count,'observation':observation,
                     'numerator':n,'denominator':d,'fraction':f,'eligibility':status,'reasons':list(reasons),
                     'native_execution_id':run.get('id'),'execution_status':run.get('execution_status'),
                     'extraction_status':run.get('extraction_status'),'recount_status':run.get('recount_status'),
                     'runtime_identity_status':run.get('runtime_identity_status'),'direct_parity_status':run.get('direct_parity_status'), 'source_artifact':source,
                     'source_sha256':sources[source]})
    def _native_auth_record(run):
        # R3-04: bind M4 authority to the recorded execution identity (run
        # directory), not only to the mode inferred from optional record fields;
        # older comparator/copy Core records without native_reference stay gated.
        identity = run.get('id') or ''
        native_identity = (identity.startswith('comparator/') if run['population'] == 'all_prepared_pairs'
                           else identity.startswith('copies/'))
        if run.get('mode') != 'native_prime_editing' and not native_identity:
            return None
        if run['population'] == 'all_prepared_pairs':
            return getattr(getattr(result, 'target_metrics', None), 'target_crispresso_native_pe', None)
        if run['population'] == 'confident_copy_cohort':
            copy_entry = getattr(result, 'copies', {}).get(run.get('copy'))
            return getattr(copy_entry, 'native', None)
        return None
    def native_row(run, name, definition, **kw):
        reasons = list(kw.pop('reasons', ()))
        status = kw.pop('status', 'REPORTABLE')
        if run['population'] == 'confident_copy_cohort':
            gate = getattr(result,'anchor_evidence',{}).get('copy_routing_eligibility',{})
            affected = gate.get('reason_codes',{}).get(run.get('copy'),[])
            if affected:
                reasons.extend(affected)
                if status == 'REPORTABLE':
                    status = 'BIOLOGICAL_INTERPRETATION_BLOCKED'
        if run.get('runtime_identity_status') != 'VERIFIED':
            reasons.append('UNQUALIFIED_RUNTIME')
            if status == 'REPORTABLE':
                status = 'UNQUALIFIED_RUNTIME'
        add(NATIVE,name,definition,run['population'],source='native_runs.json',copy=run.get('copy'),run=run,status=status,reasons=list(dict.fromkeys(reasons)),**kw)
    for run in native['runs']:
        extracted = run['extraction_status']=='PASS'
        add(QC,'Native execution and reconciliation','Stored execution, extraction, original allele-table recount and direct reproduction states.',
            run['population'],source='native_runs.json',copy=run.get('copy'),run=run,status=run['execution_status'],reasons=run['reasons'])
        for ref,positions in run.get('include_idxs',{}).items():
            add(QC,'Effective quantification window','Zero-based included positions recorded by the native executable.',
                run['population'],source='native_runs.json',copy=run.get('copy'),ref=ref,run=run,
                observation=json.dumps(positions),status=run['extraction_status'])
        if not extracted:
            native_row(run,'Native measurements','Native extraction did not produce verified counts.',status=run['extraction_status'],reasons=run['reasons'])
            continue
        for k,v in run['counts'].items():
            if k not in ('numerator','denominator'):
                native_row(run,k,'Integer reconciled to the native mapping or alignment output.',count=v)
        for ref,counts in run['per_reference'].items():
            for k,v in counts.items():
                native_row(run,k,'Integer in the native per-reference quantification table.',ref=ref,count=v)
        if 'numerator' in run['counts']:
            counts = run['counts']
            auth = _native_auth_record(run)
            if auth is not None and auth.status != 'REPORTABLE':
                native_row(run,'Prime-edited reference fraction','Reads assigned to Prime-edited divided by all native aligned reads; qualified fraction withheld per authoritative M4 eligibility.',
                           ref='Prime-edited',observation=f"Raw native counts: {counts['numerator']} / {counts['denominator']}",
                           value=(None, None, None), status=auth.status, reasons=auth.reason_codes)
            else:
                native_row(run,'Prime-edited reference fraction','Reads assigned to Prime-edited divided by all native aligned reads.',
                           ref='Prime-edited',value=ratio(counts['numerator'],counts['denominator']),
                           status='REPORTABLE' if counts['denominator'] else 'NOT_ASSESSABLE',
                           reasons=[] if counts['denominator'] else ['NO_ALIGNED_READS'])
    evidence = getattr(result, 'anchor_evidence', None) or {}
    nuclease_exec = getattr(getattr(result, 'provenance', None), 'execution', None) or {}
    is_standard = evidence.get('analysis_profile') == 'standard' or nuclease_exec.get('analysis_profile') == 'standard'
    if evidence.get('exact_requested') is False:
        add(QC,'Independent Exact PE','Not requested. Native reconciliation remains mandatory.',
            'all_prepared_pairs', status='NOT_RUN',reasons=['EXACT_PE_NOT_REQUESTED'],observation='Not requested')
    elif evidence.get('analysis_profile') == 'standard':
        add(QC,'Analysis profile','Standard CRISPResso2-based profile: raw-pair reconstruction, observability, copy routing, '
            'copy Core, extension and raw-pair two-site pipelines were not requested or executed.','all_prepared_pairs',
            status='NOT_REQUESTED',reasons=['ADVANCED_ANALYSIS_NOT_REQUESTED'],observation='standard')
    elif nuclease_exec.get('analysis_profile') == 'standard':
        add(QC,'Analysis profile','Standard CRISPResso2-based profile: authoritative single-reference CRISPResso2 2.3.4 variant calling.',
            'single_copy_identity',status='PASS',reasons=[],observation='standard')
    for computation, failure in sorted(evidence.get('supplementary_failures', {}).items()):
        parts = computation.split('/')
        add(QC,'Supplementary measurement unavailable','An optional PEAnalyzer computation failed and was isolated; '
            'only measurements that depend on it are withheld. Native CRISPResso counts are unaffected.',
            'confident_copy_cohort' if parts[0] == 'copies' else 'all_prepared_pairs',
            copy=parts[1] if parts[0] in ('copies','anchors') and len(parts) > 2 else None,
            status='NOT_ASSESSABLE',reasons=[failure['reason_code']],
            observation=f"{computation}: {failure.get('error_type', 'reconciliation')}")
    if not native['runs']:
        add(NATIVE,'Native execution','No native execution is recorded for this sample and target.','all_prepared_pairs',
            source='native_runs.json',status='NOT_RUN',reasons=native['reasons'])
    if mode == 'precise_edit':
        target_rec = result.target_metrics.total_precise_pe
        add(INDEPENDENT,target_rec.metric_name,'Exact intended products divided by exact WT plus exact intended products from raw paired-end reconstruction, subject to population eligibility.',
            target_rec.population_scope, copy=target_rec.copy_id, value=ratio(target_rec.numerator,target_rec.denominator),
            status=target_rec.status, reasons=target_rec.reason_codes)
        if target_rec.products:
            for field in ('exact_wt','exact_pe','denominator_exclusions','unresolved_unassessable'):
                add(QC,field,'Diagnostic observed count in the canonical classification population.',
                    target_rec.population_scope,copy=target_rec.copy_id,count=getattr(target_rec.products,field),status=target_rec.status,reasons=target_rec.reason_codes)
        for copy_metrics in result.copies.values():
            rec = copy_metrics.precise
            add(DERIVED,rec.metric_name,'Exact intended products divided by exact WT plus exact intended products in CRISPResso aligned alleles of the confidently routed copy cohort.',
                rec.population_scope, copy=rec.copy_id, value=ratio(rec.numerator,rec.denominator), status=rec.status, reasons=rec.reason_codes)
            if rec.products:
                for field in ('exact_wt','exact_pe','denominator_exclusions','unresolved_unassessable'):
                    add(QC,field,'Diagnostic observed count in the copy-routed CRISPResso aligned allele population.',
                        rec.population_scope,copy=rec.copy_id,count=getattr(rec.products,field),status=rec.status,reasons=rec.reason_codes)
        backend_merge_reasons = sorted(result.anchor_evidence.get('observability',{}).get('target',{}).get('backend_reason_counts',{}))
        anchors = result.anchor_evidence.get('backend_metrics',{})
        supp_failures = evidence.get('supplementary_failures', {})
        for copy,anchor in anchors.items():
            eh = anchor.get('exact_haplotype')
            run = next((r for r in native['runs'] if r.get('id') in (f'comparator/{copy}', f'anchors/{copy}')), None)
            if len(result.copies) == 1:
                if eh is None and f'anchors/{copy}/exact_haplotypes' in supp_failures:
                    add(DERIVED,'CRISPResso allele exact intended PE fraction',
                        'Full-amplicon exact intended PE divided by exact WT plus exact intended PE in CRISPResso aligned alleles.',
                        'all_prepared_pairs', ref=copy, value=(None,None,None), status='BLOCKED',
                        reasons=['ALLELE_EXACT_INTERPRETATION_FAILED'], run=run)
                elif eh:
                    if backend_merge_reasons:
                        add(DERIVED,'CRISPResso allele exact intended PE fraction',
                            'Full-amplicon exact intended PE divided by exact WT plus exact intended PE in CRISPResso aligned alleles.',
                            'all_prepared_pairs', ref=copy, observation=f"Raw allele counts: {eh['numerator']} / {eh['denominator']}",
                            value=(None,None,None), status='BLOCKED', reasons=backend_merge_reasons, run=run)
                    else:
                        d_eh = eh['denominator']
                        add(DERIVED,'CRISPResso allele exact intended PE fraction',
                            'Full-amplicon exact intended PE divided by exact WT plus exact intended PE in CRISPResso aligned alleles.',
                            'all_prepared_pairs', ref=copy, value=ratio(eh['numerator'], d_eh),
                            status='REPORTABLE' if d_eh else 'NOT_ASSESSABLE',
                            reasons=[] if d_eh else ['ZERO_EXACT_DENOMINATOR'], run=run)
                        aligned_n = eh.get('aligned_reads', 0)
                        add(DERIVED,'CRISPResso allele exact intended PE among aligned reads',
                            'Full-amplicon exact intended PE divided by all CRISPResso aligned reads.',
                            'all_prepared_pairs', ref=copy, value=ratio(eh['numerator'], aligned_n),
                            status='REPORTABLE' if aligned_n else 'NOT_ASSESSABLE',
                            reasons=[] if aligned_n else ['NO_ALIGNED_READS'], run=run)
            insertion = anchor.get('insertion_products')
            if insertion:
                for name,n in insertion['counts'].items():
                    add(DERIVED,'Insertion product · '+name,insertion['method'],insertion['scope'],ref=copy,count=n,run=run)
            elif is_standard and run and run.get('extraction_status') == 'PASS' and 'info' in run.get('paths', {}):
                from peanalyzer.backend.metrics import allele_table_categories
                try:
                    categories = allele_table_categories(owned(output, run['paths']['info']))
                except Exception as exc:  # noqa: BLE001 - supplementary allele summary isolated from native exports
                    add(QC,'Supplementary measurement unavailable',
                        'Optional allele-table product summary failed and was isolated; native CRISPResso counts are unaffected.',
                        'all_prepared_pairs', copy=copy, status='NOT_ASSESSABLE',
                        reasons=['ALLELE_PRODUCT_INTERPRETATION_FAILED'],
                        observation=f"anchors/{copy}/allele_product_summary: {type(exc).__name__}", run=run)
                else:
                    scope_note = ('all_prepared_pairs' if len(result.copies) == 1
                                  else f'Alignment to {copy} anchor (all_prepared_pairs; unrouted)')
                    for cat_name, cat_count in categories.items():
                        add(DERIVED,'Allele table · '+cat_name,
                            'PEAnalyzer full-allele category derived from CRISPResso2 detailed allele table (not a native CRISPResso class).',
                            scope_note, ref=copy, count=cat_count, run=run)
        for scope, policies in result.derived_metrics.items():
            for policy,rec in policies.items():
                add(INDEPENDENT,'Family tolerance · '+policy,'PE-family products divided by WT-family plus PE-family products under the named policy.',
                    scope,copy=rec.copy_id,value=ratio(rec.numerator,rec.denominator),status=rec.status,reasons=rec.reason_codes)
        routes = result.anchor_evidence.get('copy_routing_eligibility',{})
        for copy,reasons in routes.get('reason_codes',{}).items():
            add(QC,'Copy routing eligibility','Evaluation of copy retention for observed paired read lengths and positional Phred qualities.',
                'confident_copy_cohort',copy=copy,status='NOT_ASSESSABLE' if reasons else 'PASS',reasons=reasons)
        for copy, ext in result.anchor_evidence.get('extension_alleles',{}).items():
            add(QC,'Extension polymorphism product note',
                'Copy carries a natural polymorphism within the pegRNA RTT/extension; RTT-converted products differ from declared prime_edited_sequence and are excluded from total_precise_pe.',
                'confident_copy_cohort', copy=copy, status=ext['status'], reasons=ext.get('reason_codes',[]))
            ext_counts = ext.get('counts',{})
            for k,v in ext_counts.items():
                add(DERIVED,k,'Extension allele class from a conventional WT-reference alignment.', 'confident_copy_cohort',
                    copy=copy,count=v,status=ext['status'],reasons=ext.get('reason_codes',[]))
            if ext.get('status') == 'REPORTABLE' and ext_counts:
                num = ext_counts.get('intended_snp_retained', 0) + ext_counts.get('intended_snp_converted', 0)
                den = ext_counts.get('exact_wt', 0) + num
                add(DERIVED,'Extension-inclusive intended PE fraction',
                    'Copy-routed WT-aligned exact products carrying the intended edit (with natural copy SNP either retained or RTT-converted) divided by exact WT plus both edited forms.',
                    'confident_copy_cohort', copy=copy, value=ratio(num, den),
                    status='REPORTABLE' if den else 'NOT_ASSESSABLE',
                    reasons=[] if den else ['ZERO_EXACT_DENOMINATOR'])
        site_path = owned(output, 'intended_sites.json')
        if site_path.exists():
            src = site_path.name
            sources[src] = digest(site_path)
            source = Source(name=src,artifact_id='sites',sha256=sources[src],size_bytes=str(site_path.stat().st_size),kind='json',downloadable=True)
            raw = read_json(site_path)
            for p in site_panels(raw,source,result.sample_id,result.target_id,canonical_record=result.target_metrics.total_precise_pe):
                if p.method=='Exact WT or intended product':
                    continue
                group = DERIVED if 'CRISPResso' in p.method else INDEPENDENT if p.measurements else QC
                copy = p.population.removeprefix('Copy · ') if p.population.startswith('Copy · ') else None
                run = next((r for r in native['runs'] if r['id']=='core_sites'),None) if 'CRISPResso' in p.method else None
                ref = p.population.removeprefix('Alignment to ').removesuffix(' reference') if p.population.startswith('Alignment to ') else None
                for m in p.measurements:
                    value = tuple(None if v is None else int(v) for v in (m.numerator,m.denominator)) + (m.fraction,)
                    unavailable = m.fraction is None and p.status in ('ASSESSED','REPORTABLE')
                    add(group,p.method+' · '+m.name,p.definition,p.population,source=src,copy=copy,ref=ref,
                        value=value,status='NOT_ASSESSABLE' if unavailable else p.status,
                        reasons=['NO_ASSESSABLE_DENOMINATOR'] if unavailable else p.reasons,run=run)
                if not p.measurements or p.evidence:
                    for f in p.evidence:
                        if f.name in ('WT','A_only','B_only','AB','other_mixed','unassessable','Assessable pairs') or f.name.startswith(('qc · ','site_exclusions · ','site_orientation · ')):
                            if f.value is not None and f.value.isascii() and f.value.isdecimal():
                                add(group,p.method+' · '+f.name,p.definition,p.population,source=src,copy=copy,ref=ref,
                                    count=int(f.value),status=p.status,reasons=p.reasons,run=run)
                        elif not p.measurements:
                            add(QC,p.method+' · '+f.name,'Stored sample assessment evidence.',p.population,
                                source=src,copy=copy,ref=ref,observation=f.value,status=p.status,reasons=p.reasons,run=run)
                if p.reasons:
                    add(QC,p.method,p.definition,p.population,source=src,copy=copy,ref=ref,status=p.status,reasons=p.reasons,run=run)
    elif result.metric_contract_version != 'empty-nuclease-control-v1':
        multi = hasattr(result,'combined')
        populations = [(None,result.combined),*result.copies.items()] if multi else [(result.target.copy_name,result)]
        for copy, record in populations:
            reportable = record.status == 'REPORTABLE'
            for k,v in record.metrics.items():
                add(DERIVED,k,'Reads with the named window outcome divided by the assessable aligned reads in this population.',
                    'confident_copy_cohort' if multi and copy else 'combined_target' if multi else 'single_copy_identity',
                    copy=copy,
                    observation=None if reportable else f"Raw cohort counts: {v.numerator} / {v.denominator}",
                    value=(v.numerator,v.denominator,v.fraction) if reportable else (None,None,None),
                    status=record.status,reasons=record.reason_codes)
        for reason,count in (getattr(result,'aligned_exclusion_reasons',None) or {}).items():
            add(QC,reason,'Aligned reads excluded from the selected window assessment.','combined_target',count=count)
    qc_path = owned(output,'sample_qc.json')
    if qc_path.exists():
        sources[qc_path.name] = digest(qc_path)
        qc = read_json(qc_path)
        add(QC,'Prepared read depth',f"Configured minimum {qc['minimum_prepared_read_pairs']} prepared pairs. Sample role {qc['sample_role']}.",
            'all_prepared_pairs',source=qc_path.name,count=qc['prepared_read_pairs'],status=qc['depth_status'])
    return dict(contract='measurement-catalog-v1',**base,rows=rows,native_source='native_runs.json',
                native_source_sha256=sources['native_runs.json'],
                native_artifacts=[dict(id=r['id'],paths=r['paths'],sha256=r['sha256']) for r in native['runs']])


def rendered(doc):
    out = io.StringIO(newline='')
    writer = csv.writer(out,delimiter='\t',lineterminator='\n')
    writer.writerow(COLUMNS)
    def cells(row):
        return [', '.join(row[k]) if k=='reasons' else row[k] for k in COLUMNS]
    for row in doc['rows']:
        writer.writerow(cells(row))
    page = ['<!doctype html><html lang="en"><meta charset="utf-8"><title>Sample measurements</title>',
            '<h1>'+html.escape(doc['sample_id']+' · '+doc['target'])+'</h1>',
            '<p>Fractions are stored on a scale from 0 to 1. Missing ratios have no numeric value.</p>']
    for group in GROUPS:
        page.extend(['<h2>'+html.escape(group)+'</h2>','<table><thead><tr>',
                     *(f'<th scope="col">{k}</th>' for k in COLUMNS),'</tr></thead><tbody>'])
        for row in doc['rows']:
            if row['measurement_source']==group:
                page.append('<tr>'+''.join(f'<td>{html.escape(str(v)) if v is not None else "—"}</td>' for v in cells(row))+'</tr>')
        page.append('</tbody></table>')
    page.append('<h2>Native reproduction and original artifacts</h2>')
    for run in doc['native_artifacts']:
        page.append('<h3>'+html.escape(run['id'])+'</h3><ul>')
        for role, path in run['paths'].items():
            page.append('<li><a href="./'+html.escape(path,quote=True)+'">'+html.escape(role)+'</a> · '+html.escape(path)+'</li>')
        page.append('</ul>')
    page.append('</html>')
    return {'measurements.json':json.dumps(doc,indent=2,allow_nan=False)+'\n',
            'measurements.tsv':out.getvalue(),'measurements.html':'\n'.join(page)}


def write_measurement_exports(output,result):
    for name,contents in rendered(make_document(output,result)).items():
        with owned(Path(output),name).open('x',encoding='utf-8',newline='') as stream:
            stream.write(contents)


def verify_measurement_exports(output,result):
    for name,contents in rendered(make_document(output,result)).items():
        if owned(Path(output),name).read_bytes()!=contents.encode():
            raise WorkflowError('MEASUREMENT_EXPORT_MISMATCH',name)
