"""JADE export projection. Inputs come exclusively from the verified catalog."""
from collections import defaultdict
from .summary_tables import tables, values

COLORS = dict(PASS='D4F1E2', WARNING='FFE9A8', BLOCKED='FFD2A1', FAILED='FFB8B8',
              NOT_RUN='E6E9EB', NOT_ASSESSABLE='E6E9EB')


def state(status, warnings=None):
    if status == 'REPORTABLE':
        return 'WARNING' if warnings else 'PASS'
    if status in ('Missing result','Not requested','NOT_REQUESTED'):
        return 'NOT_RUN'
    return status


def fraction(n, d):
    return n/d if d is not None and d>0 and n is not None and 0 <= n <= d else None


def count_cell(value):
    """Preserve counts longer than Excel's 15-digit numeric precision as text."""
    if value is None:
        return None
    text = str(value)
    return int(text) if text.isdecimal() and len(text)<=15 else text


def individual(rows):
    """Reconstruct the unpooled native observation from reconciled integer fields."""
    groups = defaultdict(list)
    for r in rows:
        if (r.native_execution_id or '').startswith('comparator/') and r.population=='all_prepared_pairs':
            groups[r.sample_id, r.target, r.native_execution_id].append(r)
    for (sid,target,run), items in sorted(groups.items()):
        first = items[0]
        valid = first.execution_status=='COMPLETED' and first.extraction_status==first.recount_status=='PASS'
        def count(key, ref=None):
            found = [int(r.integer_count) for r in items if r.measurement==key and r.reference==ref
                     and r.integer_count is not None]
            return found[0] if valid and len(found)==1 else None
        n,d,u = count('Reads_aligned','Prime-edited'),count('aligned_reads'),count('Unmodified','Prime-edited')
        if n is not None and u is not None and u>n:
            u=None
        reasons = sorted({code for r in items for code in r.reasons})
        label = 'NOT_RUN' if first.execution_status=='NOT_RUN' else 'FAILED'
        if valid:
            if d==0:
                label='NOT_ASSESSABLE'
            elif fraction(n,d) is None:
                label='BLOCKED'
            else:
                label='WARNING' if reasons else 'PASS'
        yield [sid,target,run,label,n,d,fraction(n,d),u,fraction(u,d),first.execution_status,
               first.extraction_status,first.recount_status,first.runtime_identity_status,', '.join(reasons) or None]


def projection(view, plan, samples, definitions):
    original = tables(view, samples, definitions)
    opts = getattr(plan,'normalized_options',{}).get('jade')
    if not opts:
        return original
    pe = view.mode=='precise_edit'
    refs = list(individual(view.measurement_rows))
    summary, _ = original.pop('Summary')
    original.pop('Definitions')
    summary[0] = list(summary[0])
    summary[0][5] = 'Analysis mode'
    summary[0].append('Unmodified Prime-edited reference %' if pe else 'Substitution-only %')
    if pe:
        summary[0].append('Unmodified PE reads')
    qc = [['Sample','Target','Reference','Measurement','Status','Reason code','Interpretation']]
    if pe:
        for sample in samples:
            sid = sample['barcode_id']
            for target in plan.targets:
                key=[sid,target.target_name,'comparator/'+target.copy_name]
                if not any(r[:3]==key for r in refs):
                    from peanalyzer.pe_reference import native_reference
                    reason=native_reference(target).error or 'NO_EXECUTION_RECORD'
                    refs.append([*key,'NOT_RUN',None,None,None,None,None,'NOT_RUN','NOT_RUN','NOT_RUN',None,reason])
        refs.sort(key=lambda row:row[:3])
    control = opts.get('background_control')
    if control:
        summary[0].extend(['Control barcode','Raw minus control','Correction status'])
    observed = {(o.sample_id,o.target,o.metric_name):o for o in view.observations
                if o.copy_name is None and not o.routing_conditioned and o.policy_id is None
                and o.population_scope=='target_all_prepared'}
    metric = 'target_crispresso_native_pe' if pe else 'indel_fraction'
    for row in summary[1:]:
        sid,target = row[1:3]
        row[5] = opts['mode'].title()
        reasons = (row[10] or '').split(', ')
        warnings = [x for x in reasons if x and (opts['depth_warning'] or not x.startswith('Prepared depth '))]
        primary = observed.get((sid,target,metric))
        anchors = [r for r in refs if r[:2]==[sid,target]]
        if pe:
            candidates = {r[8] for r in anchors}
            extra = next(iter(candidates)) if row[6] is not None and len(candidates)==1 and len(anchors)==len(plan.targets) and all(r[4:6]==[int(row[7]),int(row[8])] for r in anchors) else None
            if len({tuple(r[4:6]) for r in anchors if r[6] is not None})>1:
                warnings.append('ANCHOR_DEPENDENT_RESULT')
            if any(r[6] is not None for r in anchors) and row[6] is None:
                warnings.append('Individual observations available in CRISPResso. Do not pool.')
        else:
            sub = observed.get((sid,target,'substitution_only_fraction'))
            extra = values(sub)[0] if sub and primary and sub.population_id==primary.population_id and row[6] is not None else None
        row.append(extra)
        if pe:
            row.append(anchors[0][7] if anchors and extra is not None else None)
        if control:
            other = observed.get((control,target,metric))
            valid = (other and primary and primary.sample_role=='experimental'
                     and other.sample_role=='biological_negative_control' and other.target==primary.target
                     and other.definition==primary.definition and row[6] is not None and values(other)[0] is not None)
            if not valid and sid!=control:
                warnings.append('INCOMPATIBLE_OR_MISSING_CONTROL')
        row[9] = state(row[9],warnings)
        row[10] = ', '.join(warnings) or None
        for i in [7,8,11,12]:
            row[i] = count_cell(row[i])
        if control:
            row.extend([control, row[6]-other.fraction if valid else None,
                        'Selected control' if sid==control else 'Descriptive only' if valid else 'Missing or incompatible control, role or population'])
        for warning in warnings:
            qc.append([sid,target,'All',metric,row[9],warning,
                       'Use separate reference results only.' if row[6] is None else 'Review QC before comparing samples.'])
    for r in refs:
        impact = {
            'FAILED':'Backend execution or extraction failed. No numeric interpretation.',
            'NOT_RUN':'The anchor did not run. Inspect reference compatibility and input depth.',
            'NOT_ASSESSABLE':'No assessable aligned reads.',
            'BLOCKED':'Inconsistent or missing counts. No certified percentage.'
        }.get(r[3],'All prepared pairs, separate run. No chromosome attribution.')
        qc.append([r[0],r[1],r[2],metric,r[3],r[-1],impact])
    for panel in view.scientific_panels:
        if panel.reasons:
            qc.append([panel.sample_id,panel.target,panel.population,panel.method,panel.status,
                       ', '.join(panel.reasons),panel.definition or None])
    for o in view.observations:
        if o.reasons:
            qc.append([o.sample_id,o.target,o.copy_name,o.metric_name,state(o.status),', '.join(o.reasons),
                       'Withheld or excluded. See detailed QC.' if o.fraction is None else o.definition])
    params = [['Parameter','Effective value'],['Package',plan.software_identity.pipeline_version],
              ['Code SHA-256',plan.software_identity.package_code_sha256],
              ['CRISPResso',plan.backend_identity.version],['Image',plan.backend_identity.runtime_digest]]
    from peanalyzer.pe_reference import native_reference, outside_window
    from peanalyzer.geometry import aligner, intended_edits
    if pe:
        for target in plan.targets:
            orientation=native_reference(target)
            params.append([target.copy_name+' / orientation',orientation.orientation])
            matches=aligner().align(target.wt_sequence,target.prime_edited_sequence)
            try:
                unique = len(matches)==1
            except OverflowError:
                unique = False
            edits=intended_edits(target,matches[0]) if unique else None
            params.append([target.copy_name+' / intended edits (supplied WT, zero-based)',str(edits) if edits is not None else 'Ambiguous alignment'])
            for panel in view.scientific_panels:
                if panel.method=='Effective CRISPResso window' and panel.population=='Target population · '+target.copy_name:
                    import json
                    pos=next((json.loads(f.value) for f in panel.evidence if f.name=='original_wt_positions' and f.value),None)
                    included=not outside_window(edits,pos) if edits is not None and pos is not None else 'Not assessable'
                    params.append([panel.sample_id+' / '+target.copy_name+' / all intended edits covered',included])
    params.extend([k,str(v)] for k,v in sorted(opts.items()) if v is not None)
    for run in view.native_runs:
        params.extend([run.sample_id+' / '+run.run_id+' / '+f.name,f.value] for f in run.evidence if f.value is not None)
    for panel in view.scientific_panels:
        if 'window' in panel.method.lower() or 'orientation' in panel.method.lower():
            params.extend([panel.sample_id+' / '+panel.population+' / '+f.name,f.value] for f in panel.evidence)
    pct = {7,15} if pe else {7,15,16,17,20}
    if control:
        pct.add(len(summary[0])-1)
    sheets={'Summary':(summary,pct)}
    if not pe and 'Original CRISPResso2' in original:
        sheets['CRISPResso']=original['Original CRISPResso2']
    if pe:
        for row in refs:
            for column in (4,5,7):
                row[column]=count_cell(row[column])
        sheets['CRISPResso']=([['Barcode','Target','Anchor run','Status','Prime-edited','Aligned','Native PE %',
                               'Unmodified PE','Unmodified PE %','Execution','Extraction','Recount','Runtime','Reasons'],*refs],{7,9})
        precise = [r[:12] for r in original['Independent measurements'][0] if r[0] is not None]
        for row in precise[1:]:
            row[9]=state(row[9])
            for column in (4,5,6,8):
                row[column]=count_cell(row[column])
        sheets['Precise PE']=(precise,{4,8})
    copies=[['Barcode','Target','Assigned copy','Metric','Status','Numerator','Denominator','Fraction','Reasons']]
    for o in view.observations:
        if o.copy_name:
            copies.append([o.sample_id,o.target,o.copy_name,o.metric_name,state(o.status),*values(o)[1:],values(o)[0],', '.join(o.reasons) or None])
    if len(copies)>1:
        for row in copies[1:]:
            row[5:7]=map(count_cell,row[5:7])
        sheets['Chromosome']=(copies,{8})
    if not pe and 'Nuclease summary' in original:
        sheets['Indel']=original['Nuclease summary']
    variation = [['Barcode','Target','Anchor','Status','Classification','Reads','Interpretation']]
    for panel in view.scientific_panels:
        if panel.method=='Reference variation':
            for f in panel.evidence or [None]:
                variation.append([panel.sample_id,panel.target,panel.population,panel.status,
                                  f.name if f else 'Not assessable',int(f.value) if f else None,panel.definition])
    if len(variation)>1:
        sheets['Reference variation']=(variation,set())
    definitions[0]=('JADE version',plan.software_identity.pipeline_version)
    definitions.extend([('Individual runs','Each anchor uses all prepared pairs. Never sum, average or infer chromosome origin.'),
                        ('Unmodified PE','Unmodified Prime-edited reads inside the effective window / aligned reads.'),
                        ('Background','Optional unbounded raw minus matched biological negative control. Descriptive only. No uncertainty adjustment.'),
                        ('Coordinates','Effective include indices are zero-based, in backend orientation. See Parameters.')])
    sheets.update({'QC':(qc,set()),'Parameters':(params,set()),'Definitions':(definitions,set())})
    sheets.update(original)
    return sheets
