"""Pinned single-reference Core execution and authoritative allele reconciliation."""
import csv
import io
import json
import shutil
from peanalyzer.performance import backend_run
import subprocess
import tempfile
import zipfile
from pathlib import Path

from peanalyzer.analysis_verify import verify_analysis_output
from peanalyzer.backend.pooled import BackendError,utc_now
from peanalyzer.backend.metrics import COUNTERS,integer,table,child_file,aligned_partition
from peanalyzer.backend.comparator import normalize_include_idxs
from peanalyzer.demux_verify import read_json,sha256_file
from peanalyzer.metrics.production import RUNTIME_DIGEST,digest
from peanalyzer.provenance import software_provenance
from peanalyzer.workflow_storage import atomic_json
from peanalyzer.nuclease.models import allele,aggregate,NucleaseMetricResult,Provenance
from peanalyzer.nuclease.targets import NucleaseTarget
from peanalyzer.nuclease.qualification import validate_arguments,validate_population

LIMITATIONS=[
    'CRISPResso2 2.3.4 is the sole variant caller. Counts and net sizes are quantification-window specific.',
    'MULTICOPY_NUCLEASE_UNSUPPORTED: only single-copy panels are qualified; PE routing is never used.',
    'Demultiplexing, preparation and backend preprocessing/alignment define the available population; unaligned causes are unknown unless demonstrated.',
    'Substitution position spectra are deferred; authoritative detailed event fields and count-level metrics are retained.',
    'This analysis uses CRISPResso2 with an explicit quantification window derived from the experimentally mapped/reported TIGR–Tas cleavage geometry when tigr_tas_v1 is selected. It does not reproduce unpublished paper options.',
    'No automatic biological interpretation; net-zero indel alleles remain indels.'
]


def parse_nuclease_child(root,target,expected_pairs):
    """Read integer calls, never infer events from aligned strings or FASTQs."""
    root=Path(root);data=read_json(root/'CRISPResso2_info.json');running=data['running_info']
    if running['version']!='2.3.4' or not running.get('end_time_string'):raise ValueError('UNQUALIFIED_OR_INCOMPLETE_BACKEND')
    namespace=running['args']
    if namespace.get('_type')!='argparse.Namespace':raise ValueError('BACKEND_ARGUMENTS_INVALID')
    arguments=namespace['value']
    validate_arguments(arguments,target.scientific_identity['backend_settings'])
    refs=data['results']['refs']
    if set(refs)!={'Reference'} or refs['Reference']['sequence']!=target.wt_sequence:raise ValueError('BACKEND_REFERENCE_MISMATCH')
    expected=sorted(p for a,b in target.window['intervals'] for p in range(a,b+1))
    if normalize_include_idxs(refs['Reference']['include_idxs'],len(target.wt_sequence))!=expected:raise ValueError('BACKEND_WINDOW_MISMATCH')
    counters={k:integer(running['alignment_stats'][k]) for k in COUNTERS}
    aligned=counters['N_CACHED_ALN']+counters['N_COMPUTED_ALN'];unaligned=counters['N_CACHED_NOTALN']+counters['N_COMPUTED_NOTALN']
    if counters['N_TOT_READS']!=aligned+unaligned:raise ValueError('ALIGNMENT_COUNTER_RECONCILIATION_FAILED')
    mapping_rows=table(child_file(root,running['mapping_stats_filename']))
    if len(mapping_rows)!=1:raise ValueError('invalid mapping row inventory')
    mapping={k:integer(v) for k,v in mapping_rows[0].items()}
    if (mapping['READS IN INPUTS']!=expected_pairs or mapping['READS AFTER PREPROCESSING']!=counters['N_TOT_READS']
        or mapping['READS ALIGNED']!=aligned or expected_pairs<counters['N_TOT_READS']
        or any(mapping[k]!=counters[k] for k in COUNTERS[1:])):raise ValueError('MAPPING_RECONCILIATION_FAILED')
    totals={k:integer(v) for k,v in data['results']['alignment_stats']['counts_total'].items()}
    if set(totals)!={'Reference'}:raise ValueError('unexpected reference totals')
    quant=table(child_file(root,running['quant_of_editing_freq_filename']))
    discarded=integer(data['results']['alignment_stats']['counts_discarded']['Reference'])
    if (len(quant)!=1 or quant[0]['Amplicon']!='Reference' or integer(quant[0]['Reads_aligned_all_amplicons'])!=aligned
        or integer(quant[0]['Reads_aligned'])!=totals['Reference'] or integer(quant[0]['Reads_in_input'])!=expected_pairs
        or integer(quant[0]['Discarded'])!=discarded):raise ValueError('QUANTIFICATION_RECONCILIATION_FAILED')
    with zipfile.ZipFile(child_file(root,running['allele_frequency_table_zip_filename'])) as archive:
        name=running['allele_frequency_table_filename']
        if Path(name).name!=name or archive.namelist().count(name)!=1:raise ValueError('invalid allele archive member')
        with archive.open(name) as stream:
            reader=csv.DictReader(io.TextIOWrapper(stream),delimiter='\t')
            if not reader.fieldnames or len(reader.fieldnames)!=len(set(reader.fieldnames)):raise ValueError('invalid allele header')
            rows=list(reader)
    alleles=[allele(r) for r in rows]
    if any(a.authoritative_fields['Reference_Sequence'].replace('-','')!=target.wt_sequence for a in alleles):raise ValueError('ALLELE_REFERENCE_MISMATCH')
    partition=aligned_partition(data,rows,totals)
    if sum(partition.values())!=aligned:raise ValueError('ALIGNED_PARTITION_MISMATCH')
    validate_population(partition['ambiguous_aligned_reads'],partition['discarded_aligned_reads'])
    counts,metrics,sizes=aggregate(alleles,aligned)
    if counts['unmodified']!=integer(quant[0]['Unmodified']) or sum(counts[k] for k in ('substitution_only','indel_only','indel_plus_substitution'))!=integer(quant[0]['Modified']):
        raise ValueError('ALLELE_MODIFIED_RECONCILIATION_FAILED')
    return dict(backend_input_reads=expected_pairs,reads_after_preprocessing=counters['N_TOT_READS'],
        aligned_reads=aligned,unaligned_reads=unaligned,alignment_counters=counters,mapping_statistics=mapping,
        class_counts=counts,metrics=metrics,fraction_of_indel_reads_by_net_size=sizes,alleles=alleles)


def run_nuclease_metrics(*, analysis_root, sample_id, targets, analysis_id, output, core, runtime_digest,
                         analysis_profile='advanced'):
    """Publish only a complete metric; leave failed native artifacts in a private attempt."""
    from peanalyzer.nuclease.multicopy import check_panel
    from peanalyzer.workflow_publication import rename_exclusive

    if analysis_profile not in ('advanced', 'standard'):
        raise ValueError('analysis_profile must be advanced or standard')
    if not targets:
        raise ValueError('NUCLEASE_TARGET_REQUIRED')
    if analysis_profile == 'standard' and len(targets) > 1:
        raise ValueError('standard profile supports single-reference indel_nuclease only; multi-copy panels require advanced')
    if core.version != '2.3.4' or runtime_digest != RUNTIME_DIGEST:
        raise ValueError('UNQUALIFIED_BACKEND_RUNTIME')
    targets = [NucleaseTarget.model_validate(target.model_dump()) for target in targets]
    check_panel(targets)
    verified = verify_analysis_output(Path(analysis_root))
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('output must be new')
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.'+output.name+'.incomplete-', dir=output.parent))
    try:
        if len(targets) == 1:
            result = _single_reference(stage, verified, sample_id, targets[0], analysis_id, core, runtime_digest,
                                       analysis_profile=analysis_profile)
        else:
            result = _multiple_references(stage, verified, sample_id, targets, analysis_id, core, runtime_digest)
        (stage/'result.json').write_text(result.model_dump_json(indent=2)+'\n')
        (stage/'execution_failures.json').write_text('{}\n')
        rename_exclusive(stage, output)
        return result
    except BaseException as exc:
        # The publication layer can inventory this exact attempt. It must never
        # adopt it as a completed result or confuse it with an older attempt.
        exc.native_attempt_path = stage
        exc.add_note(f'Native artifacts retained in private attempt {stage}')
        raise


def run_multicopy_metrics(*, analysis_root, sample_id, targets, analysis_id, output, core, runtime_digest):
    if len(targets) < 2:
        raise ValueError('MULTICOPY_PANEL_REQUIRES_MULTIPLE_REFERENCES')
    return run_nuclease_metrics(analysis_root=analysis_root, sample_id=sample_id, targets=targets,
                                analysis_id=analysis_id, output=output, core=core, runtime_digest=runtime_digest)


def _single_reference(stage, verified, sample_id, target, analysis_id, core, runtime_digest, *,
                      analysis_profile='advanced'):
    sample=verified.manifest['samples'][sample_id]
    for mate in (1,2):
        entry=sample['files'][f'r{mate}'];dest=stage/f'input_R{mate}.fastq.gz'
        shutil.copyfile(verified.root/entry['path'],dest)
        if sha256_file(dest)!=entry['sha256']:raise ValueError('SOURCE_CHANGED')
    argv=[core.path,'-r1','input_R1.fastq.gz','-r2','input_R2.fastq.gz','--amplicon_seq',target.wt_sequence,
        '--quantification_window_coordinates',target.window['coordinates'],
        '--exclude_bp_from_left','0','--exclude_bp_from_right','0',
        '--name','nuclease','--output_folder','output','--write_detailed_allele_table',
        '--keep_intermediate']
    execution=dict(analysis_mode='indel_nuclease',identity_mechanism='single_copy_identity',
        scientific_identity=target.scientific_identity,argv=argv,cwd=str(stage),software=software_provenance(),
        runtime_digest=runtime_digest,version_probe=core.probe,started_at=utc_now(),status='running',
        **({'analysis_profile': 'standard'} if analysis_profile == 'standard' else {}))
    atomic_json(stage/'execution.json', execution)
    with (stage/'stdout.txt').open('w') as out,(stage/'stderr.txt').open('w') as err:
        result=backend_run(argv,cwd=stage,stdout=out,stderr=err,check=False)
    execution.update(return_code=result.returncode,ended_at=utc_now(),
                     status='failed' if result.returncode else 'completed')
    atomic_json(stage/'execution.json', execution)
    if result.returncode:raise BackendError('COMMAND_FAILED',f'nuclease Core exit {result.returncode}: '+(stage/'stderr.txt').read_text()[-2000:])
    child=stage/'output/CRISPResso_on_nuclease'
    before={p.relative_to(stage).as_posix():sha256_file(p) for p in sorted(stage.rglob('*')) if p.is_file()}
    parsed=parse_nuclease_child(child,target,sample['pairs'])
    if before!={p.relative_to(stage).as_posix():sha256_file(p) for p in sorted(stage.rglob('*')) if p.is_file()}:raise ValueError('BACKEND_SOURCE_CHANGED')
    arguments=read_json(child/'CRISPResso2_info.json')['running_info']['args']['value']
    # Paths may vary, but the resolved inputs must be the verified staged files.
    for mate in (1,2):
        resolved=Path(arguments[f'fastq_r{mate}'])
        if not resolved.is_absolute():resolved=stage/resolved
        if resolved.resolve()!=(stage/f'input_R{mate}.fastq.gz').resolve():
            raise ValueError('BACKEND_INPUT_LINEAGE_MISMATCH')
    execution['resolved_backend_arguments']=arguments
    if verify_analysis_output(verified.root).manifest_sha256!=verified.manifest_sha256:raise ValueError('SOURCE_CHANGED')
    atomic_json(stage/'execution.json', execution)
    artifacts={p.relative_to(stage).as_posix():sha256_file(p) for p in sorted(stage.rglob('*')) if p.is_file()}
    import hashlib
    metric=NucleaseMetricResult(sample_id=sample_id,target_id=target.target_name,analysis_id=analysis_id,target=target,
        status='REPORTABLE' if parsed['aligned_reads'] else 'NOT_ASSESSABLE',reason_codes=[] if parsed['aligned_reads'] else ['NO_ALIGNED_READS'],
        **parsed,provenance=Provenance(target_definitions_sha256=digest([target.model_dump()]),
            wt_sha256=hashlib.sha256(target.wt_sequence.encode()).hexdigest(),prepared_manifest_sha256=verified.manifest_sha256,
            prepared_sample=sample,runtime_digest=runtime_digest,crispresso_version=core.version,
            scientific_identity=target.scientific_identity,execution=execution,artifacts=artifacts),limitations=LIMITATIONS)
    return metric


def _multiple_references(stage, verified, sample_id, targets, analysis_id, core, runtime_digest):
    from collections import Counter
    from peanalyzer.fastq import read_fastq
    from peanalyzer.nuclease.multicopy import calculate, sequence_key, MECHANISM
    from peanalyzer.nuclease.models import MulticopyNucleaseResult

    from peanalyzer.nuclease.native_panel import run_native_panel
    run_native_panel(stage/'native_panel', verified, sample_id, targets, core, runtime_digest)
    runs = {}
    merged_counts = None
    for target in targets:
        child = stage/'references'/target.copy_name
        child.mkdir(parents=True)
        run = _single_reference(child, verified, sample_id, target, analysis_id, core, runtime_digest)
        (child/'reference_metric.json').write_text(run.model_dump_json(indent=2)+'\n')
        (child/'execution_failures.json').write_text('{}\n')
        fastq = 'output/CRISPResso_on_nuclease/out.extendedFrags.fastq.gz'
        if run.provenance.artifacts.get(fastq) != sha256_file(child/fastq):
            raise ValueError('NUCLEASE_MERGED_EVIDENCE_MISMATCH')
        observed = Counter(sequence_key(r.sequence.decode().upper()) for r in read_fastq(child/fastq))
        if sum(observed.values()) != run.reads_after_preprocessing or (merged_counts is not None and merged_counts != observed):
            raise ValueError('NUCLEASE_MERGED_POPULATION_MISMATCH')
        merged_counts = observed
        runs[target.copy_name] = run
    if verified.manifest_sha256 != verify_analysis_output(verified.root).manifest_sha256:
        raise ValueError('SOURCE_CHANGED')
    reasons = {}
    population, combined, copies = calculate(targets, runs, merged_counts, exclusion_counts=reasons)
    result = MulticopyNucleaseResult(sample_id=sample_id, target_id=targets[0].target_name, analysis_id=analysis_id,
        targets=targets, windows={t.copy_name:t.window for t in targets}, population=population, copies=copies,
        status=combined.status, reason_codes=combined.reason_codes, combined=combined, merged_counts=dict(merged_counts),
        window_observability='selected_interval_union_v2', aligned_exclusion_reasons=reasons,
        reference_runs=runs, provenance=dict(target_definitions_sha256=digest([t.model_dump() for t in targets]),
            prepared_manifest_sha256=run.provenance.prepared_manifest_sha256, prepared_sample=run.provenance.prepared_sample,
            merged_population_sha256=digest(dict(merged_counts)), method=MECHANISM, runtime_digest=runtime_digest, crispresso_version=core.version))
    return result
