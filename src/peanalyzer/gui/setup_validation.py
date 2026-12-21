"""Compile previews with existing metadata, geometry and DAG authorities only."""
import csv
import hashlib
import io
import json
from pydantic import ValidationError
from peanalyzer import __version__
from peanalyzer.schemas import biological_role, pcr_control_role
from peanalyzer.schemas import Config, Sample, Target, Identifier
from peanalyzer.nuclease.targets import NucleaseTarget
from peanalyzer.validation import load_samples, load_targets, _csv_value, metadata_warnings
from peanalyzer.barcodes import Catalog, bundled_catalog, load_catalog, validate_catalog_matching, extraction_rules
from peanalyzer.analysis_fastq import PreparationConfig, resolve_trims
from peanalyzer.aggregation import condition_key
from peanalyzer.fastq import paired_fastq
from peanalyzer.demux_verify import verify_demux_output
from peanalyzer.geometry import geometry
from peanalyzer.workflow import _demux_samples, scientific_target
from peanalyzer.workflow_models import dag
from peanalyzer.routing import RoutingPolicy, policy_identity
from peanalyzer.metrics.production import RUNTIME_DIGEST
from peanalyzer.workflow_storage import digest, owned
from peanalyzer.gui.projection import fields
from peanalyzer.gui.setup_models import (SetupIssue, TargetPreview, PlanPreview, PreviewStage,
    DraftValidation)

BASE = '40bd8ad8844fd07ce8a138b5520f7f0ec948030f'


class MemoryCSV:
    """Use the exact backend CSV loaders without writing draft metadata to disk."""
    def __init__(self, rows, label):
        self.label = label
        stream = io.StringIO(newline='')
        writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(key for row in rows for key in row)))
        writer.writeheader()
        writer.writerows([{k: str(v).lower() if isinstance(v, bool) else v for k,v in r.items()} for r in rows])
        self.text = stream.getvalue()

    def open(self, **kwargs):
        return io.StringIO(self.text, newline='')

    def __str__(self):
        return self.label


def target_values(row):
    raw = row.model_dump()
    if raw['analysis_mode'] == 'indel_nuclease':
        profile = raw.pop('profile')
        if profile == 'explicit':
            raw.pop('tigr_target_sequence'); raw.pop('tigr_window')
        else:
            raw.pop('quantification_window_coordinates')
            raw['nuclease_profile'] = profile
    return {k: _csv_value(k, v) if isinstance(v,str) else v for k,v in raw.items()}


def compile_draft(content, revision, references, protected):
    issues, target_previews, sample_rows, target_rows, input_evidence = [], [], [], [], {}
    def issue(step, field, code, message, severity='ERROR', detail=None):
        issues.append(SetupIssue(step=step,field=field,code=code,message=message,severity=severity,detail=detail))
    def errors(step):
        return any(i.step==step and i.severity=='ERROR' for i in issues)
    def model_issues(exc,step,prefix,fallback):
        if isinstance(exc,ValidationError):
            for e in exc.errors(include_url=False,include_input=False):
                suffix='.'.join(map(str,e['loc']))
                if step=='samples' and not suffix and e['msg']=='Value error, paired samples require block_id':
                    suffix='block_id'
                field=prefix+('.'+suffix if suffix else '.'+fallback)
                issue(step,field,'SCHEMA_VALIDATION',e['msg'])
        else:
            text=str(exc); field=prefix+'.'+fallback
            if step=='samples' and 'dpi must' in text:field=prefix+'.dpi'
            if step=='target':
                if any(t in text for t in ('TIGR','target must','target not','multiple physical')):field=prefix+'.tigr_target_sequence'
                elif 'window' in text or 'interval' in text or 'coordinate' in text:field=prefix+'.quantification_window_coordinates'
            issue(step,field,'METADATA_VALIDATION',text)
    if not content.analysis_name.strip():
        issue('samples','analysis_name','REQUIRED','Provide an analysis name.')
    if not content.samples:
        issue('samples','samples','REQUIRED','Add at least one biological sample.')
    for index,row in enumerate(content.samples):
        try: Sample.model_validate({k:_csv_value(k,v) if isinstance(v,str) else v for k,v in row.model_dump().items()})
        except ValueError as exc:model_issues(exc,'samples',f'samples.{index}','sample_name')
    config=Config.model_validate({'schema_version':1,'demux':{'profile':content.library_profile}})
    try:
        if not content.min_analyzable_reads.isascii() or not content.min_analyzable_reads.isdecimal():
            raise ValueError
        minimum = int(content.min_analyzable_reads)
        if minimum < 1:
            raise ValueError
        config.qc.min_analyzable_reads = minimum
    except ValueError:
        issue('configuration','min_analyzable_reads','INVALID_DEPTH','Enter a positive whole number for the advisory read-depth threshold.')
    catalog=load_catalog(bundled_catalog()) if content.library_profile=='qi_hitom_v1' else Catalog([],authoritative=False)
    if content.samples and not errors('samples'):
        try:
            sample_rows=sorted(load_samples(MemoryCSV([r.model_dump() for r in content.samples],'Draft samples'),catalog),key=lambda r:r.barcode_id)
            safety,_=validate_catalog_matching(catalog,config.demux.max_mismatches)
            rules=extraction_rules(config.demux,catalog)
        except ValueError as exc:issue('samples','samples','SAMPLE_METADATA',str(exc))
    if content.analysis_mode is None:
        issue('mode','analysis_mode','REQUIRED','Select Precise Edit or Indel / Nuclease.')
    if not content.targets:
        issue('target','targets','REQUIRED','Add a target definition.')
    for index,row in enumerate(content.targets):
        if row.analysis_mode!=content.analysis_mode:
            issue('target',f'targets.{index}','MODE_MISMATCH','Target fields must match the selected analysis mode.');continue
        try:
            values=target_values(row)
            cls=NucleaseTarget if row.analysis_mode=='indel_nuclease' else Target
            cls.model_validate(values)
        except ValueError as exc:
            fallback='tigr_target_sequence' if row.analysis_mode=='indel_nuclease' and row.profile=='tigr_tas_v1' else 'quantification_window_coordinates' if row.analysis_mode=='indel_nuclease' else 'prime_edited_sequence'
            model_issues(exc,'target',f'targets.{index}',fallback)
    jade = {}
    if content.qc_mode is not None and content.analysis_profile is not None:
        issue('mode','analysis_profile','CONFLICTING_PROFILES','Select one JADE policy or an explicit legacy profile.')
    effective_profile = content.analysis_profile or 'advanced'
    if content.targets and not errors('target'):
        try:
            csv_rows=[{k:'' if v is None else v for k,v in target_values(r).items()} for r in content.targets]
            target_rows=sorted(load_targets(MemoryCSV(csv_rows,'Draft targets')),key=lambda t:(t.target_name,t.copy_name))
            if len({t.target_name for t in target_rows})!=1:raise ValueError('MULTI_TARGET_EXECUTION_UNSUPPORTED: one biological target is required')
            if content.analysis_mode=='precise_edit':
                g=geometry(target_rows,min_distinguishing_sites=RoutingPolicy().min_distinguishing_sites,reference_only=True)
                # Preserve backend routing gates: a blocked copy route can still permit target metrics.
                for reason in g['reasons']:
                    code=reason['code']
                    target_error=code in {'PE_GUIDE_REFERENCE_MISMATCH_UNSUPPORTED','PE_GUIDE_ORIENTATION_UNSUPPORTED','NONUNIQUE_SPACER_LOCATION','PE_EXTENSION_LOCATION_UNSUPPORTED'}
                    explanations = {
                        'PE_REFERENCE_REVERSE_COMPLEMENTED': 'The backend uses reverse-complemented WT and intended references. Experimental guide sequences retain their supplied orientation.',
                        'PE_EXTENSION_COPY_POLYMORPHISM': 'A natural copy difference intersects the experimental extension. The expected natural copy sequence is preserved and native PE compatibility is restricted.',
                        'INTENDED_EDIT_OUTSIDE_PREDICTED_WINDOW': 'An intended edit falls outside the predicted quantification window. The completed backend run records its effective positions.',
                        'PE_EXTENSION_LOCATION_UNSUPPORTED': 'The complete experimental extension could not be placed uniquely on the intended reference.',
                    }
                    if content.qc_mode in ('standard','direct') and code=='PE_EXTENSION_LOCATION_UNSUPPORTED':
                        from peanalyzer.pe_reference import native_reference
                        if any(native_reference(t).error is None for t in target_rows):
                            target_error=False
                    message = explanations.get(code, 'Backend reference geometry: ' + code)
                    if reason.get('copy'):
                        message = reason['copy'] + ' · ' + message
                    if code in {'NONUNIQUE_REFERENCE_ALIGNMENT','NONUNIQUE_EDIT_ALIGNMENT'}:
                        message+=' — Copy/native routing-related metric families may be unavailable; target-level metrics remain subject to execution validation.'
                    issue('target','targets',code,message,'ERROR' if target_error else 'WARNING',json.dumps(reason,sort_keys=True))
                if effective_profile == 'standard':
                    from peanalyzer.pe_reference import native_reference
                    if any(r['code'] == 'PE_EXTENSION_COPY_POLYMORPHISM' for r in g['reasons']) or any(native_reference(t).error is not None for t in target_rows):
                        issue('mode','analysis_profile','STANDARD_PROFILE_UNSUPPORTED',
                              'This target cannot be evaluated by unrouted native prime-editing references across all copies (for example, natural copy polymorphism in the pegRNA extension). Select "Advanced — CRISPResso2 plus independent verification" to run copy-routed and extension-allele analysis.',
                              'ERROR')
                    else:
                        if len(target_rows) > 1:
                            issue('mode','analysis_profile','STANDARD_PROFILE_LIMITATION',
                                  'Standard runs target-level native CRISPResso2 quantification and allele-table summaries only; per-copy biological routing and raw-pair verification are not executed (select Advanced if per-copy attribution is required).',
                                  'WARNING')
                        from peanalyzer.workflow_sites import two_substitutions
                        if two_substitutions(target_rows):
                            issue('mode','analysis_profile','STANDARD_PROFILE_TWO_SITE_SCOPE',
                                  'Standard derives two-site outcomes from CRISPResso2 aligned allele tables; independent paired-Q30 and full-template raw-pair linkage require Advanced.',
                                  'WARNING')
                for t in target_rows:
                    info = g['copies'][t.copy_name]
                    if info.get('outside_predicted_window'):
                        issue('target', 'targets', 'INTENDED_EDIT_OUTSIDE_PREDICTED_WINDOW',
                              f"{t.copy_name} · Intended edits outside the predicted window are listed in reference annotations. The completed backend run records the effective positions.",
                              'WARNING', json.dumps(info['outside_predicted_window'], sort_keys=True))
                    ref = info.get('native_reference', {})
                    notes = []
                    if ref:
                        notes.append(f"Spacer strand relative to supplied WT: {ref['orientation']}. Original to backend coordinate transform: {ref['coordinate_transform']}.")
                        ext = ref['extension_match']
                        notes.append(f"Experimental extension match: {ext['status']}.")
                        for mismatch in ext.get('mismatches', []):
                            notes.append(f"Extension index {mismatch['experimental_extension_index']}, expected {mismatch['expected']}, observed {mismatch['observed']} at original intended position {mismatch['original_pe_position']} (zero-based).")
                    target_previews.append(TargetPreview(target_name=t.target_name,copy_name=t.copy_name,wt_sequence=t.wt_sequence,intended_sequence=t.prime_edited_sequence,
                        annotation=fields(info),scientific_configuration=fields(scientific_target(t)),configuration_notes=notes))
            else:
                from peanalyzer.nuclease.multicopy import check_panel
                from peanalyzer.gui.scientific_projection import window_name
                check_panel(target_rows)
                if effective_profile == 'standard' and len(target_rows) > 1:
                    issue('mode','analysis_profile','STANDARD_PROFILE_UNSUPPORTED',
                          'Multi-copy Indel / Nuclease panels require flanking-marker copy reconciliation, which is not executed in Standard. Select "Advanced — CRISPResso2 plus independent verification" to analyze multiple nuclease copies.',
                          'ERROR')
                for t in target_rows:
                    notes = ['CRISPResso2 2.3.4 qualified backend requirement',
                             'Substitutions retained; current insertion semantics require both anchors in the selected window.',
                             'End exclusions 0/0; each backend run uses a single WT reference.',
                             'Ambiguous aligned population must be zero; discarded aligned population must be zero.',
                             'All 58 resolved scientific fields are locked.',
                             f'{window_name(t.window)} · positions {t.window["coordinates"]} on the supplied copy.']
                    target_previews.append(TargetPreview(target_name=t.target_name,copy_name=t.copy_name,wt_sequence=t.wt_sequence,intended_sequence=None,
                        annotation=fields(t.window),scientific_configuration=fields(t.scientific_identity['backend_settings']), configuration_notes=notes))
        except (ValueError,KeyError) as exc:issue('target','targets','TARGET_VALIDATION',str(exc))
    trims=None
    preparation=None
    try:
        parsed=[None if not v.strip() else int(v) for v in (content.trim_r1,content.trim_r2)]
        preparation=PreparationConfig(r1_analysis_trim_5p=parsed[0],r2_analysis_trim_5p=parsed[1])
        if content.input_mode=='run' and sample_rows and not errors('samples'):
            summary={'resolved_config':config.model_dump(),'extraction_profile':{'rules':{k:v.model_dump() for k,v in rules.items()}},'barcode_catalog':{'matching_safety':safety}}
            trims=resolve_trims(summary,preparation)
        elif (parsed[0] is None)!=(parsed[1] is None):raise ValueError('Supply both analysis trim sizes.')
    except ValueError as exc:issue('configuration','trim_r1','PREPARATION_CONFIG',str(exc))
    try:
        if content.input_mode=='run':
            if content.demux is not None:raise ValueError('Raw pool input cannot also select a demux archive.')
            for role in ('r1','r2'):
                ref=getattr(content,role)
                if not ref:issue('samples',role,'REQUIRED','Select '+role.upper()+'.')
            if content.r1 and content.r2:
                r1=references.resolve(content.r1,'fastq');r2=references.resolve(content.r2,'fastq')
                if r1.samefile(r2):raise ValueError('R1 and R2 must be distinct input files.')
                input_evidence={role:references.identity(ref) for role,ref in [('r1',content.r1),('r2',content.r2)]}
                pairs=0
                for pair in paired_fastq(r1,r2):
                    if trims and any(len(r.sequence)<=n for r,n in zip(pair,trims)):raise ValueError('Read length must exceed configured analysis trim.')
                    pairs+=1
                input_evidence['paired_records']=str(pairs)
                if pairs==0 and any(not pcr_control_role(s.sample_role) for s in sample_rows):issue('samples','r1','EMPTY_INPUT','The paired FASTQ population is empty.')
        else:
            if content.r1 or content.r2:raise ValueError('Verified demux input cannot also select raw R1/R2.')
            if not content.demux:issue('samples','demux','REQUIRED','Select a verified demux archive.')
            else:
                root=references.resolve(content.demux,'demux')
                verified=verify_demux_output(root)
                if sample_rows:_demux_samples(verified,sample_rows)
                if preparation is not None:
                    trims=resolve_trims(verified.summary,preparation)
                    for sample in verified.samples:
                        for pair in paired_fastq(sample.r1,sample.r2):
                            if any(len(record.sequence)<=trim for record,trim in zip(pair,trims)):
                                raise ValueError('Archived read length must exceed configured analysis trim.')
                input_evidence={'demux':references.identity(content.demux)}
    except (OSError,ValueError) as exc:issue('samples','demux' if content.input_mode=='analyze' else 'r1','INPUT_VALIDATION',str(exc))
    output=None
    output_identity=None
    if content.output_root:
        try:
            from pydantic import TypeAdapter
            leaf=TypeAdapter(Identifier).validate_python(content.workspace_name)
            parent=references.resolve(content.output_root,'output_root');destination=owned(parent,leaf)
            if destination.exists():raise ValueError('Output destination already exists; select a new workspace name.')
            reserved=[*protected,*[p for key,p in references.paths.items() if references.entries[key].kind!='output_root']]
            if any(destination==p or p.is_relative_to(destination) or (p.is_dir() and destination.is_relative_to(p)) for p in reserved):
                raise ValueError('Output proposal overlaps protected scientific inputs/workspaces.')
            output=references.label(content.output_root)+' / '+leaf
            output_identity=digest(str(destination))
        except (OSError,ValueError) as exc:issue('configuration','workspace_name','OUTPUT_PROPOSAL',str(exc))
    if sample_rows and target_rows:
        # Same metadata key as PE and nuclease aggregation; no statistics execution.
        replicates={}
        indices={_csv_value('barcode_id',row.barcode_id):index for index,row in enumerate(content.samples)}
        for target_name in sorted({t.target_name for t in target_rows}):
            for sample in sample_rows:
                if not biological_role(sample.sample_role):
                    continue
                key=(condition_key(sample),target_name,sample.biological_replicate)
                replicates.setdefault(key,[]).append(sample)
        for (_,target_name,replicate),samples in replicates.items():
            if len(samples)>1:
                affected=', '.join(f'{s.barcode_id} ({s.sample_name})' for s in samples)
                message=f'Duplicate biological_replicate {replicate!r} within condition and target {target_name!r}: {affected}.'
                for sample in samples:
                    issue('samples',f'samples.{indices[sample.barcode_id]}.biological_replicate',
                        'DUPLICATE_BIOLOGICAL_REPLICATE',message)
        for warning in metadata_warnings(sample_rows,target_rows,config):
            issue('target','targets','BACKEND_METADATA_WARNING',warning,'WARNING')
    preview=None
    compiled=None
    if content.qc_mode and target_rows and not errors('target'):
        from peanalyzer.policy import Policy
        try:
            policy = Policy(mode=content.qc_mode,exact=content.exact,chromosome=content.chromosome,
                            auto_orientation=content.auto_orientation,depth_warning=content.depth_warning,
                            background_control=content.background_control)
            effective_profile, jade = policy.resolve(target_rows)
        except ValueError as exc:
            issue('mode','analysis_profile','INVALID_POLICY',str(exc))
    if not any(i.severity=='ERROR' for i in issues):
        backend=dict(package_version=__version__,backend_base=BASE,crispresso_required='2.3.4',runtime_digest_required=RUNTIME_DIGEST,
            executable_probed=False,qualification='Declared qualified runtime only. Execution checks version and executable bytes; Docker image identity is not attested.')
        normalized=dict(**({'jade':jade} if jade else {}),mode=content.analysis_mode,source_mode=content.input_mode,samples=[r.model_dump() for r in sample_rows],
            targets=[scientific_target(t) for t in target_rows],inputs=input_evidence,
            demux_config=config.model_dump(),preparation=dict(r1_analysis_trim_5p=trims[0],r2_analysis_trim_5p=trims[1]),
            routing_policy=policy_identity(RoutingPolicy()) if content.analysis_mode=='precise_edit' else ('single_copy_identity' if len(target_rows)==1 else 'conservative_flanking_markers_v1'),
            statistics='summarize',backend=backend,
            **({'analysis_profile':'standard'} if effective_profile=='standard' else {}))
        # The same validated compiler output feeds both Review and execution.
        # Full effective catalogs matter even when some barcodes are not samples.
        catalog_rows=[dict(direction=direction,barcode_id=key,sequence=value)
            for direction in sorted(catalog.ends) for key,value in sorted(catalog.ends[direction].items())]
        def csv_text(rows):
            return MemoryCSV([{key:'' if value is None else value for key,value in row.items()} for row in rows],'Canonical execution metadata').text
        files={'samples.csv':csv_text([r.model_dump() for r in sample_rows]),
            'targets.csv':csv_text([t.model_dump() for t in target_rows]),
            'config.json':json.dumps(config.model_dump(),sort_keys=True,separators=(',',':'))+'\n',
            'barcodes.csv':csv_text(catalog_rows)}
        normalized['catalog_sha256']=hashlib.sha256(files['barcodes.csv'].encode()).hexdigest()
        science=digest(normalized)
        compiled=dict(science=normalized,files=files)
        nodes=dag(content.input_mode,[s.barcode_id for s in sample_rows],sorted({t.target_name for t in target_rows}))
        def stage_label(n):
            if n.stage_kind=='routing':
                if content.analysis_mode=='indel_nuclease':
                    return 'Single-copy identity check' if len(target_rows)==1 else 'Copy marker assessment'
                if jade and not jade['chromosome']:
                    return 'Copy routing not requested'
                if effective_profile=='standard':
                    return 'Profile gate (Standard — routing not requested)'
            return n.stage_kind
        stages=[PreviewStage(stage_id=n.stage_id,kind=n.stage_kind,label=stage_label(n),dependencies=n.dependencies,output_path=n.output_path) for n in nodes]
        config_view = ({'analysis_profile':'standard'} if effective_profile=='standard' else {}) | {k:normalized[k] for k in ('demux_config','preparation','routing_policy','statistics')}
        if jade:
            from peanalyzer.performance import capacity
            workers, limits=capacity(content.workers)
            config_view.update(jade=jade,workers=workers,resource_limits=limits,cache=content.cache)
        preview=PlanPreview(analysis_name=content.analysis_name,analysis_mode=content.analysis_mode,analysis_profile=effective_profile,source_mode=content.input_mode,
            sample_count=str(len(sample_rows)),sample_ids=[s.barcode_id for s in sample_rows],samples=fields({s.barcode_id:s.model_dump() for s in sample_rows}),
            inputs=fields(input_evidence),target_name=target_rows[0].target_name,copy_count=str(len(target_rows)),targets=target_previews,
            configuration=fields(config_view),stages=stages,output_proposal=output,
            scientific_identity_sha256=science,plan_identity_sha256=digest(dict(scientific_identity=science,analysis_name=content.analysis_name,output=output_identity)),
            backend_identity=fields(backend),deferred=['Resume / force / recovery','Contrast creation',
                'Runtime and native population qualification at execution' if effective_profile=='standard' else 'Runtime, population and PE routing qualification at execution'])
    result=DraftValidation(revision=revision,draft_digest=digest(content),status='VALID' if preview else 'INVALID',issues=issues,targets=target_previews if not errors('target') else [],preview=preview)
    result._compiled=compiled
    return result
