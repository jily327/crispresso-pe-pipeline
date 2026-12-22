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



def reference_rows(plan, rows, observations):
    """One presentation for both GUI and Excel. Never certify an aggregate here."""
    from peanalyzer.pe_reference import native_reference
    opts = plan.normalized_options['jade']
    groups = {(r[0],r[1],r[2]): r for r in individual(rows)}
    errors = {t.copy_name:native_reference(t).error for t in plan.targets}
    reasons = defaultdict(set)
    for o in observations:
        reasons[o.sample_id,o.target].update(o.reasons)
    for sample in plan.samples:
        for target in plan.targets:
            key = (sample['barcode_id'],target.target_name,'comparator/'+target.copy_name)
            error = errors[target.copy_name]
            row = groups.setdefault(key,[*key,'NOT_RUN',None,None,None,None,None,'NOT_RUN',
                                         'NOT_RUN','NOT_RUN',None,'NO_EXECUTION_RECORD'])
            if error and row[3]=='NOT_RUN':
                row[-1]=error
    by_target=defaultdict(list)
    for row in groups.values():
        by_target[row[0],row[1]].append(row)
    for key, anchors in by_target.items():
        active = []
        codes = reasons[key]
        if any(errors.values()):
            active.append(('extension_policy','REFERENCE_INCOMPATIBLE'))
        if (len({tuple(r[4:6]) for r in anchors if r[6] is not None})>1
                or 'ANCHOR_DEPENDENT_NATIVE_RESULT' in codes):
            active.append(('consistency_policy','ANCHOR_DEPENDENT_RESULT'))
        if any(c.startswith(('NONUNIQUE_', 'AMBIGUOUS_REFERENCE','MIXED_REFERENCE_STRANDS')) for c in codes):
            active.append(('ambiguity_policy','REFERENCE_ALIGNMENT_AMBIGUOUS'))
        for row in anchors:
            if row[6] is None:
                continue
            flags = set(row[-1].split(', ') if row[-1] else [])
            if row[12] != 'VERIFIED':
                flags.add('UNQUALIFIED_RUNTIME')
            flags.update(code for _,code in active)
            if any(opts.get(k)=='strict' for k,_ in active):
                # Raw integers, execution, extraction, recount and original files remain visible.
                row[3],row[6],row[8]='BLOCKED',None,None
                flags.add('INDIVIDUAL_PERCENTAGE_WITHHELD')
            elif flags:
                row[3]='WARNING'
            row[-1]=', '.join(sorted(flags)) or None
    return [groups[k] for k in sorted(groups)]


def effective_window(view, observation):
    from .summary_tables import window_text
    if view.mode=='indel_nuclease':
        return window_text(view,observation.sample_id,observation.target)
    windows=[]
    for panel in view.scientific_panels:
        if (panel.method=='Effective CRISPResso window' and panel.population.startswith('Target population · ')
                and panel.sample_id==observation.sample_id and panel.target==observation.target):
            fields={f.name:f.value for f in panel.evidence}
            coords=fields.get('original_wt_positions')
            if not coords or coords in ('null','[]'):
                return None
            windows.append((panel.population,fields.get('coordinate_system'),coords))
    return sorted(windows) or None


def difference(primary, controls, barcode, window):
    """Select one explicit control by barcode. No pooling, substitution or clipping."""
    matches=[o for o in controls if o.sample_id==barcode]
    if not matches:
        return None,'CONTROL_MISSING'
    if len(matches)!=1:
        return None,'CONTROL_AMBIGUOUS'
    other=matches[0]
    if primary is None or primary.sample_role!='experimental' or other.sample_role!='biological_negative_control':
        return None,'CONTROL_ROLE_MISMATCH'
    if (primary.target,primary.metric_name,primary.definition)!=(other.target,other.metric_name,other.definition):
        return None,'CONTROL_DEFINITION_MISMATCH'
    for o in (primary,other):
        if (o.population_scope!='target_all_prepared' or o.copy_name is not None or o.routing_conditioned
                or o.policy_id is not None):
            return None,'CONTROL_POPULATION_MISMATCH'
        if (o.status!='REPORTABLE' or o.fraction is None or o.numerator is None or o.denominator is None
                or fraction(int(o.numerator),int(o.denominator)) is None):
            return None,'CONTROL_OR_SAMPLE_UNAVAILABLE'
    current=window(primary)
    if not current or current!=window(other):
        return None,'CONTROL_WINDOW_MISMATCH'
    return primary.fraction-other.fraction,None


def projection(view, plan, samples, definitions, *, legacy_notices=False):
    original = tables(view, samples, definitions)
    opts = getattr(plan,'normalized_options',{}).get('jade')
    if not opts:
        return original
    pe = view.mode=='precise_edit'
    refs = reference_rows(plan,view.measurement_rows,view.observations) if pe else []
    summary, _ = original.pop('Summary')
    original.pop('Definitions')
    summary[0] = list(summary[0])
    summary[0][5] = 'Analysis mode'
    summary[0].append('Unmodified Prime-edited reference %' if pe else 'Substitution-only %')
    if pe:
        summary[0].append('Unmodified PE reads')
    qc = [['Sample','Target','Reference','Measurement','Status','Reason code','Interpretation']]
    from .measurement_catalog import completion_notice
    notice = None if legacy_notices else completion_notice(view)
    failed = defaultdict(list)
    if notice:
        definitions[1] = ('Workbook format', 'Native-first Summary v2 with execution notices')
        for item in notice.failures:
            failed[item.sample_id, item.target].append(item.run_id+' — BACKEND_EXECUTION_FAILED')
            qc.append([item.sample_id,item.target,item.reference,item.run_id,'FAILED',
                       ', '.join(item.reason_codes),'Backend execution failed. Review independent results in CRISPResso.'])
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
            if any('INDIVIDUAL_PERCENTAGE_WITHHELD' in (r[-1] or '') for r in anchors):
                warnings.append('Individual percentages withheld. Raw counts in CRISPResso.')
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
            controls=[v for (_,_,key),v in observed.items() if key==metric]
            corrected,issue=difference(primary,controls,control,lambda o: effective_window(view,o))
            if sid!=control and issue:
                warnings.append(issue)
        notices = failed[sid,target]
        row[9] = state(row[9],notices or warnings)
        row[10] = ', '.join(notices + warnings) or None
        for i in [7,8,11,12]:
            row[i] = count_cell(row[i])
        if control:
            row.extend([control,corrected,'Selected control' if sid==control else issue or 'Descriptive only'])
        for warning in warnings:
            qc.append([sid,target,'All',metric,row[9],warning,
                       'Use separate reference results only.' if row[6] is None else 'Review QC before comparing samples.'])
    for r in refs:
        impact = {
            'FAILED':'Backend execution or extraction failed. No numeric interpretation.',
            'NOT_RUN':'The anchor did not run. Inspect reference compatibility and input depth.',
            'NOT_ASSESSABLE':'No assessable aligned reads.',
            'BLOCKED':('Strict policy withholds this percentage. Raw counts remain available.' if 'INDIVIDUAL_PERCENTAGE_WITHHELD' in (r[-1] or '') else 'Inconsistent or missing counts. No certified percentage.')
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
    if opts.get('scope_version')==2:
        from .variation import LIMITATION
        definitions[2]=('Analysis type',view.mode)
        definitions[8]=('JADE analysis mode',opts['mode'].title())
        definitions.extend([('Reference concordance',LIMITATION),
            ('Not requested','NOT_RUN means the measurement was not requested or execution did not start. Check the reason.'),
            ('Exact PE requested',str(opts['exact'])),('Chromosome analysis requested',str(opts['chromosome']))])
    definitions.extend([('Individual runs','Each anchor uses all prepared pairs. Never sum, average or infer chromosome origin.'),
                        ('Unmodified PE','Unmodified Prime-edited reads inside the effective window / aligned reads.'),
                        ('Background','Optional unbounded raw minus matched biological negative control. Descriptive only. No uncertainty adjustment.'),
                        ('Coordinates','Effective include indices are zero-based, in backend orientation. See Parameters.')])
    sheets.update({'QC':(qc,set()),'Parameters':(params,set()),'Definitions':(definitions,set())})
    sheets.update(original)
    return sheets
