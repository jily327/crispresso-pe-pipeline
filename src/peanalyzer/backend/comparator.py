"""Qualification-only conventional Core comparator on ALL prepared pairs.

This is not a production sample report, routing bypass, or copy-level metric.
Empirical integer anchor invariance is mandatory; preflight is only necessary.
"""

import json
import shutil
from peanalyzer.performance import backend_run
import subprocess
import tempfile
from pathlib import Path

from peanalyzer.analysis_verify import verify_analysis_output
from peanalyzer.backend.metrics import parse_child, backend_failure_code
from peanalyzer.backend.pooled import FIELDS, BackendError, utc_now, backend_target
from peanalyzer.backend.pe_window import audit_window, normalize_include_idxs
from peanalyzer.pe_reference import native_reference
from peanalyzer.demux_verify import sha256_file, read_json
from peanalyzer.geometry import geometry, aligner, columns
from peanalyzer.provenance import software_provenance


COMPARISON_FIELDS=('backend_input_reads','reads_after_preprocessing','preprocessing_count_delta',
                   'aligned_reads','unaligned_reads','numerator','denominator')


def evaluate_anchors(targets, metrics):
    report=geometry(targets, reference_only=True)
    reasons=[]
    copies={t.copy_name for t in targets}
    if set(metrics)!=copies or not copies:
        reasons.append('MISSING_ANCHOR_RESULT')
    if any(r['code'] in ('NONUNIQUE_REFERENCE_ALIGNMENT','NONUNIQUE_EDIT_ALIGNMENT') for r in report['reasons']):
        reasons.append('EDIT_COORDINATES_NOT_COMPARABLE')
    signatures=set()
    anchor=sorted(targets,key=lambda t:t.copy_name)[0].wt_sequence
    mixed_strands = any(r['code']=='MIXED_REFERENCE_STRANDS_NO_COMMON_COPY_COORDINATES' for r in report['reasons'])
    if mixed_strands: reasons.append('MIXED_REFERENCE_STRANDS_NO_COMMON_COPY_COORDINATES')
    for target in ([] if mixed_strands else targets):
        mapping={b:a for a,b in columns(aligner().align(anchor,target.wt_sequence)[0]) if b is not None}
        signature=[]
        for e in report['copies'][target.copy_name]['edits']:
            p=e['wt_position'];boundary=e.get('wt_boundary')
            mapped=mapping.get(p) if p is not None else None
            mapped_boundary=(mapping.get(boundary-1,-1)+1 if mapping.get(boundary-1,-1) is not None else None) if boundary is not None else None
            if (p is not None and mapped is None) or (boundary is not None and mapped_boundary is None):
                reasons.append('EDIT_COORDINATES_NOT_COMPARABLE')
            signature.append((mapped,mapped_boundary,e['old'],e['new']))
        signatures.add(tuple(signature))
    if len(signatures)!=1:
        reasons.append('INTENDED_EDIT_STATE_DIFFERS_BETWEEN_COPIES')
    values={c:{k:m['native'][k] for k in COMPARISON_FIELDS} for c,m in metrics.items()}
    invariant=bool(values) and len({tuple(v[k] for k in COMPARISON_FIELDS) for v in values.values()})==1 and set(metrics)==copies
    if set(metrics)==copies and not invariant: reasons.append('ANCHOR_DEPENDENT_NATIVE_RESULT')
    partition_fields=('ordinary_classified_aligned_reads','ambiguous_aligned_reads','discarded_aligned_reads')
    partitions={c:{k:m['native'].get(k) for k in partition_fields} for c,m in metrics.items()}
    partition_common=(set(partitions)==copies and bool(partitions)
                      and all(v is not None for p in partitions.values() for v in p.values())
                      and len({tuple(p.values()) for p in partitions.values()})==1)
    overlap={};normalized_windows={}
    lengths={t.copy_name:len(t.wt_sequence) for t in targets}
    for c,m in metrics.items():
        if c not in copies: continue
        window=m.get('authoritative_reference_quantification_window')
        if window is None:
            reasons.append('AUTHORITATIVE_QUANTIFICATION_WINDOW_MISSING')
            continue
        try:
            window=normalize_include_idxs(window,lengths[c])
        except ValueError:
            reasons.append('AUTHORITATIVE_QUANTIFICATION_WINDOW_INVALID')
            continue
        normalized_windows[c]=window
        overlap[c]=[d['positions'][c] for d in report['diagnostics'] if d['positions'][c] in window]
        if overlap[c]: reasons.append('DIAGNOSTIC_IN_AUTHORITATIVE_QUANTIFICATION_WINDOW')
    return dict(scope='qualification_only_all_prepared_pairs_not_confident_copy_cohort',
                metric='target_crispresso_native_pe',status='BLOCKED' if reasons else 'SUPPORTED_IN_TESTED_FIXTURE',
                reasons=sorted(set(reasons)),anchor_invariant=invariant,anchors=values,
                anchor_partitions=partitions,partition_common=partition_common,
                cross_copy_length_divergence=len({len(t.wt_sequence) for t in targets})>1,
                authoritative_window_diagnostics=overlap,
                authoritative_windows=normalized_windows,
                limitation='Necessary eligibility checks and empirical invariance on this input do not qualify unseen targets or data.')


def run_comparator(analysis_root, sample_id, targets, output, core, *, runtime_identity=None, exact_requested=True):
    """Run each valid anchor independently, preserving actual backend artifacts."""
    if core.version!='2.3.4': raise BackendError('VERSION_MISMATCH','requires 2.3.4')
    verified=verify_analysis_output(Path(analysis_root))
    sample=verified.manifest['samples'][sample_id]
    output=Path(output).absolute()
    if output.exists(): raise ValueError('comparator output must be new')
    output.mkdir(parents=True)
    metrics={}; failures={}
    for target in sorted(targets,key=lambda t:t.copy_name):
        with tempfile.TemporaryDirectory(prefix='m311-comparator-') as temporary:
            work=Path(temporary)
            for mate in (1,2):
                entry=sample['files'][f'r{mate}']
                dest=work/f'input_R{mate}.fastq.gz'
                shutil.copyfile(verified.root/entry['path'],dest)
                if sha256_file(dest)!=entry['sha256']: raise ValueError('analysis input changed')
            plan=native_reference(target)
            native=plan.backend
            argv=[core.path,'-r1','input_R1.fastq.gz','-r2','input_R2.fastq.gz',
                  '--amplicon_seq',native.wt_sequence,'--name','unrouted','--output_folder','output',
                  '--write_detailed_allele_table','--keep_intermediate']
            for column,field in list(FIELDS.items())[2:]:
                value=getattr(native,field)
                if value is not None: argv.extend(['--'+column,str(value)])
            execution=dict(native_reference=plan.provenance(),scope='qualification_only_unrouted_all_prepared_reads',argv=argv,
                           started_at=utc_now(),runtime_identity=runtime_identity,software=software_provenance(),
                           analysis_manifest_sha256=verified.manifest_sha256,inputs=sample,status='running',return_code=None)
            try:
                backend_target(target)
                with (work/'stdout.txt').open('w') as out,(work/'stderr.txt').open('w') as err:
                    try:
                        run=backend_run(argv,cwd=work,stdout=out,stderr=err,check=False)
                    except OSError as exc:
                        raise BackendError('COMMAND_FAILED', str(exc)) from exc
                execution['return_code']=run.returncode
                if run.returncode: raise BackendError('COMMAND_FAILED',f'comparator Core exit {run.returncode}')
                child=work/'output/CRISPResso_on_unrouted'
                info=read_json(child/'CRISPResso2_info.json')
                refs=info['results']['refs']
                if refs['Reference']['sequence']!=native.wt_sequence or refs['Prime-edited']['sequence']!=native.prime_edited_sequence:
                    raise BackendError('BACKEND_REFERENCE_MISMATCH','comparator reference mismatch')
                metrics[target.copy_name]=parse_child(child,routed_pairs=sample['pairs'],one_input_record_per_pair=True,
                                                      preprocessing_preserves_records=False, exact_requested=exact_requested)
                audit_window(metrics[target.copy_name], plan, refs, args=info['running_info']['args']['value'])
                execution['status']='completed'
            except Exception as exc:
                code=plan.error or backend_failure_code(exc)
                failures[target.copy_name]=code
                execution.update(status='not_started' if plan.error else 'failed',error=str(exc),reason_code=code)
            finally:
                execution['ended_at']=utc_now()
                (work/'execution.json').write_text(json.dumps(execution,indent=2)+'\n')
                shutil.copytree(work,output/target.copy_name)
    result=evaluate_anchors(targets,metrics)
    if failures:
        result['reasons']=sorted((set(result['reasons'])-{'MISSING_ANCHOR_RESULT'}) | set(failures.values()))
    result['anchor_failures']=failures
    result['backend_metrics']=metrics
    (output/'comparator.json').write_text(json.dumps(result,indent=2)+'\n')
    return result
