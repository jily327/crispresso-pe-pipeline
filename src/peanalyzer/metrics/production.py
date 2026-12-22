"""Production result assembly over verified prepared/routed/Core boundaries.

No raw count dictionary is accepted as a qualified backend result. Collection
reopens the authoritative artifacts and verifies the execution's input lineage.
Archives must be immutable during collection, as at the M3.1.2 boundary.
"""

import hashlib
import json
from pathlib import Path

from peanalyzer.analysis_verify import verify_analysis_output
from peanalyzer.backend.comparator import evaluate_anchors, normalize_include_idxs, run_comparator
from peanalyzer.backend.core import run_confident_core, verify_routing_output
from peanalyzer.backend.metrics import (MetricContractError, child_file, parse_child, backend_failure_code,
                                       supplementary_failure, validated_failure_reason)
from peanalyzer.backend.pooled import BackendError, FIELDS, preflight_guides
from peanalyzer.demux_verify import read_json, sha256_file
from peanalyzer.geometry import geometry
from peanalyzer.metrics.models import (CopyMetrics, Eligibility, MetricRecord, MetricResult,
                                      Provenance, QC, Ratio, TargetMetrics)
from peanalyzer.metrics.products import (aligned_products, contradictory_products, prepared_products,
                                        selective_observability_reasons)
from peanalyzer.provenance import software_provenance
from peanalyzer.routing import RoutingPolicy, policy_identity
from peanalyzer.schemas import Target
from peanalyzer.observability import backend_merge_reason_counts, population_observability
from peanalyzer.backend.extension_alleles import read_extension, run_extension
from peanalyzer.backend.pe_window import audit_window
from peanalyzer.pe_reference import native_reference
from peanalyzer.performance import supplement_time
from peanalyzer.metrics.family import prepared_evidence, aligned_evidence, reaggregate
from peanalyzer.metrics.family_models import ProductEvidence
from peanalyzer.metrics.policy_requests import prepare_policies

RUNTIME_DIGEST = 'pinellolab/crispresso2@sha256:b7e7971a87769aa584d31d21e199a9abca5f641c4f889c2e807cb6324fc8ce0c'
LIMITATIONS = [
    'Copy metrics are routing-conditioned subpopulations, not unbiased target estimates.',
    'Insertion edit coverage can quarantine PE-bearing fragments without an equivalent WT quarantine; confident cohorts may be PE-depleted. No correction is applied.',
    'Target all-read metrics are the primary population view when eligible.',
    'Prepared exact classification requires inward-facing amplicon-end reads with a unique sequence-consistent overlap of at least 10 nt and complete reconstruction; uniquely supported exact reference products may exclude terminal read-through (0.7.1); internal fragments, gaps and disagreements are excluded.',
    'Backend preprocessing/alignment and product assessability impose additional metric-specific filters; no single stage defines every denominator.',
    'Exact and native PE fractions have different numerators and denominators; either may be higher. Direction alone does not establish editing quality.',
    'Backend unaligned causes remain unknown unless authoritative evidence establishes them. Biological origins are not inferred.',
    'Closed, correctly specified target panels and M3.1.2 geometry/placement qualification remain required; unseen panels are not biologically certified.',
    'Verification assumes immutable trusted archives; coordinated rewriting of all trusted artifacts and large-scale memory performance are not qualified.',
]


PROFILES = ('advanced', 'standard')
# Standard (CRISPResso-native) profile: supplementary measurements are not run.
NOT_REQUESTED = 'ADVANCED_ANALYSIS_NOT_REQUESTED'
# Reasons that make a record unavailable without asserting a blocking defect.
NOT_ASSESSABLE_REASONS = frozenset({'EMPTY_NEGATIVE_CONTROL', NOT_REQUESTED, 'EXACT_PE_NOT_REQUESTED'})


class GateError(ValueError):
    def __init__(self, code, message=''):
        self.code = code
        super().__init__(message or code)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def inventory(path, artifacts, label):
    if path.is_symlink() or not path.is_file():
        raise GateError('MISSING_REQUIRED_PROVENANCE', str(path))
    artifacts[label] = dict(sha256=sha256_file(path), size_bytes=path.stat().st_size)


def window_reasons(metrics, target):
    window = metrics.get('authoritative_reference_quantification_window')
    if window is None:
        return ['AUTHORITATIVE_QUANTIFICATION_WINDOW_MISSING']
    try:
        normalized = normalize_include_idxs(window, len(target.wt_sequence))
    except ValueError:
        return ['AUTHORITATIVE_QUANTIFICATION_WINDOW_INVALID']
    return [] if normalized else ['EMPTY_AUTHORITATIVE_QUANTIFICATION_WINDOW']


def load_backend(root, target, inputs, lineage_key, lineage_hash, runtime_digest, artifacts, label, *, comparator,
                 supplementary=None, products_requested=True, exact_requested=True):
    """Verify a real Core handoff and re-parse named authoritative artifacts.

    Native verification failures raise ``GateError``. Aligned-product
    interpretation is supplementary (R3-02): its failure or a product/native
    reconciliation mismatch returns ``products=None`` and is recorded in
    ``supplementary`` (keyed by computation) instead of discarding native counts.
    """
    root = Path(root)
    if root.is_symlink() or any('.incomplete-' in p for p in root.resolve().parts):
        raise GateError('MISSING_INCOMPLETE_BACKEND_METRICS')
    execution = read_json(root / 'execution.json')
    if not isinstance(execution, dict):
        raise GateError('MISSING_REQUIRED_PROVENANCE')
    if execution.get('status') != 'completed' or execution.get('return_code') != 0:
        raise GateError(validated_failure_reason(execution['reason_code']) if 'reason_code' in execution else
                        ('BACKEND_EXECUTION_FAILED' if execution.get('return_code') not in (None, 0)
                         else 'MISSING_INCOMPLETE_BACKEND_METRICS'))
    if (not isinstance(execution.get('software'), dict)
            or not execution['software'].get('pipeline_version')
            or not execution.get('started_at') or not execution.get('ended_at')
            or not isinstance(execution.get('runtime_identity'), dict)
            or execution['runtime_identity'].get('image_digest') != runtime_digest):
        raise GateError('MISSING_REQUIRED_PROVENANCE')
    if execution.get(lineage_key) != lineage_hash or execution.get('inputs') != inputs:
        raise GateError('BACKEND_INPUT_LINEAGE_MISMATCH')
    plan = native_reference(target)
    if plan.error:
        raise GateError(plan.error)
    if 'native_reference' in execution or plan.orientation == 'reverse':
        if execution.get('native_reference') != plan.provenance():
            raise GateError('BACKEND_CONFIGURATION_MISMATCH')
    native = plan.backend
    name = 'unrouted' if comparator else 'confident'
    argv = execution.get('argv', [])
    expected = ['-r1', 'input_R1.fastq.gz', '-r2', 'input_R2.fastq.gz',
                '--amplicon_seq', native.wt_sequence, '--name', name, '--output_folder', 'output',
                '--write_detailed_allele_table', '--keep_intermediate', '--suppress_report', '--suppress_plots']
    for column, field in list(FIELDS.items())[2:]:
        value = getattr(native, field)
        if value is not None:
            expected.extend(['--' + column, str(value)])
    with_reports = [item for item in expected if item not in ('--suppress_report','--suppress_plots')]
    if not argv or argv[1:] not in (expected, with_reports):
        raise GateError('BACKEND_CONFIGURATION_MISMATCH')
    inventory(root / 'execution.json', artifacts, label + '/execution.json')
    for mate in (1, 2):
        path = root / f'input_R{mate}.fastq.gz'
        entry = inputs['files'][f'r{mate}']
        if path.is_symlink() or sha256_file(path) != entry['sha256'] or path.stat().st_size != entry['size_bytes']:
            raise GateError('BACKEND_INPUT_LINEAGE_MISMATCH')
        inventory(path, artifacts, label + '/' + path.name)
    child = root / f'output/CRISPResso_on_{name}'
    if child.is_symlink() or child.parent.is_symlink():
        raise GateError('MISSING_REQUIRED_PROVENANCE')
    info = read_json(child / 'CRISPResso2_info.json')
    refs = info['results']['refs']
    if refs['Reference']['sequence'] != native.wt_sequence or refs['Prime-edited']['sequence'] != native.prime_edited_sequence:
        raise GateError('BACKEND_REFERENCE_MISMATCH')
    try:
        metrics = parse_child(child, routed_pairs=inputs['pairs'], one_input_record_per_pair=True,
                              preprocessing_preserves_records=False, exact_requested=exact_requested)
    except MetricContractError as exc:
        raise GateError(exc.code, str(exc)) from exc
    for filename in ['CRISPResso2_info.json', *(info['running_info'][key] for key in
                     ('mapping_stats_filename', 'quant_of_editing_freq_filename', 'allele_frequency_table_zip_filename'))]:
        inventory(child_file(child, filename), artifacts, label + '/child/' + filename)
    if 'native_reference' in execution:
        audit_window(metrics, plan, refs, args=info['running_info']['args']['value'])
    if supplementary is not None:
        for computation, failure in metrics.get('supplementary_failures', {}).items():
            supplementary[computation] = failure
    if not products_requested:
        return metrics, None
    try:
        products = aligned_products(child, native)
    except Exception as exc:  # noqa: BLE001 - interpretation fault isolated from native counts
        if supplementary is None:
            raise
        supplementary['aligned_products'] = supplementary_failure(exc, 'aligned_products')
        return metrics, None
    eh = metrics.get('exact_haplotype')
    if eh is None:
        if supplementary is None:
            raise GateError('BACKEND_PRODUCT_RECONCILIATION_FAILED')
        return metrics, None
    if (products.classification_input_reads != metrics['native']['aligned_reads']
            or products.exact_pe != eh['numerator']
            or products.exact_wt + products.exact_pe != eh['denominator']):
        if supplementary is None:
            raise GateError('BACKEND_PRODUCT_RECONCILIATION_FAILED')
        supplementary['aligned_product_reconciliation'] = dict(
            reason_code='BACKEND_PRODUCT_RECONCILIATION_FAILED',
            products=dict(classification_input_reads=products.classification_input_reads,
                          exact_pe=products.exact_pe, exact_wt=products.exact_wt),
            native=dict(aligned_reads=metrics['native']['aligned_reads'],
                        exact_numerator=eh['numerator'],
                        exact_denominator=eh['denominator']))
        return metrics, None
    return metrics, products


def metric(name, family, scope, pop_id, count, *, copy=None, reasons=(), native=None, products=None):
    reasons = sorted(set(reasons))
    target_exact = scope == 'target_all_prepared' and family == 'precise'
    selective = selective_observability_reasons(products.exclusion_reason_counts) if target_exact and products else []
    n = native['numerator'] if family == 'native' and native else products.exact_pe if products else None
    d = native['denominator'] if family == 'native' and native else products.exact_wt + products.exact_pe if products else None
    if family == 'precise' and 'EXACT_PE_NOT_REQUESTED' in reasons:
        status = 'NOT_RUN'
    elif 'EMPTY_NEGATIVE_CONTROL' in reasons or (reasons and set(reasons) <= NOT_ASSESSABLE_REASONS):
        status = 'NOT_ASSESSABLE'
    elif reasons:
        status = 'BLOCKED'
    elif selective:
        status, reasons = 'NOT_ASSESSABLE', selective
    elif d == 0:
        status = 'NOT_ASSESSABLE'
        reasons = ['ZERO_EXACT_DENOMINATOR' if family == 'precise' else 'ZERO_NATIVE_DENOMINATOR']
        if products:reasons+=sorted(k for k in products.exclusion_reason_counts if k.startswith(('STATE_DEPENDENT_','COPY_DEPENDENT_')))
    elif n is None or d is None:
        status, reasons = 'BLOCKED', ['MISSING_INCOMPLETE_BACKEND_METRICS']
    else:
        status = 'REPORTABLE'
    attrs = {k: native[k] for k in ('backend_input_reads', 'reads_after_preprocessing', 'aligned_reads',
             'unaligned_reads', 'preprocessing_count_delta', 'unaligned_reason_counts',
             'ordinary_classified_aligned_reads', 'ambiguous_aligned_reads', 'discarded_aligned_reads')} if native else {}
    return MetricRecord(metric_name=name, metric_family=family, population_scope=scope,
                        population_id=pop_id, population_input_reads=count, copy_id=copy,
                        routing_conditioned=copy is not None,
                        assessment_stage='prepared_pairs' if target_exact else 'backend_aligned_products',
                        status=status, numerator=n if status == 'REPORTABLE' else None,
                        denominator=d if status == 'REPORTABLE' else None, reason_codes=reasons,
                        confident_input_reads=count if copy else None,
                        backend_counts_role=('unavailable' if not native else
                                             'parallel_native_analysis' if target_exact else 'metric_filter'),
                        products=products,
                        population_denominator_exclusions=count-d if count is not None and d is not None and count>=d else None,
                        **attrs)


def combined_status(records):
    states = {r.status for r in records}
    return 'BLOCKED' if 'BLOCKED' in states else 'NOT_ASSESSABLE' if 'NOT_ASSESSABLE' in states else 'REPORTABLE'


def collect_metrics(*, analysis_root, sample_id, targets, analysis_id, comparator_root,
                    routing_root=None, copy_roots=None, runtime_digest=None, tolerance_policies=None,
                    empty_negative_control=False, analysis_profile='advanced', exact_requested=True, chromosome_requested=True):
    """Build M4 JSON from existing verified runs; never accepts cached metrics.json.

    One invocation describes one biological target and one prepared sample. The
    caller must supply its complete eligible target read population. Multi-target
    read selection is outside this API; sample/target applicability is explicit.
    Failure of copy routing does not remove reads from the target population.

    ``analysis_profile='standard'`` evaluates only the CRISPResso-native target
    measurement: raw-pair reconstruction, observability, copy routing, copy Core
    and extension analyses are not run and their records are NOT_ASSESSABLE with
    ``ADVANCED_ANALYSIS_NOT_REQUESTED``. ``'advanced'`` (default) is unchanged.
    In both profiles a supplementary failure withholds only the measurements that
    depend on it (``anchor_evidence['supplementary_failures']``).
    """
    if analysis_profile not in PROFILES:
        raise ValueError('analysis_profile must be advanced or standard')
    advanced = analysis_profile == 'advanced'
    supplementary_failures = {}
    copy_enabled = advanced and chromosome_requested
    disabled = [NOT_REQUESTED, 'EXACT_PE_NOT_REQUESTED'] if not exact_requested else [NOT_REQUESTED]
    if tolerance_policies and not exact_requested:
        raise ValueError('Tolerance policies require Independent Exact PE')
    exact_reasons = [] if advanced and exact_requested else disabled.copy()
    targets = [Target.model_validate(t.model_dump() if isinstance(t, Target) else t) for t in targets]
    tolerance_policies=prepare_policies(tolerance_policies,targets)
    if not targets or not analysis_id or len({t.target_name for t in targets}) != 1:
        raise ValueError('one nonempty biological target and analysis identifier are required')
    if len({t.copy_name.casefold() for t in targets}) != len(targets):
        raise ValueError('duplicate copy identifier')
    targets = sorted(targets, key=lambda t: t.copy_name)
    definitions_hash = digest([t.model_dump() for t in targets])
    artifacts, global_reasons, routing_reasons, native_reasons = {}, [], [], []
    runtime_reasons = []
    verified, sample, routing, route_hash, products = None, None, None, None, None
    observability={}
    if runtime_digest != RUNTIME_DIGEST:
        runtime_reasons.append('MISSING_REQUIRED_PROVENANCE' if not runtime_digest else 'UNQUALIFIED_BACKEND_RUNTIME')
    try:
        report = geometry(targets, reference_only=not advanced)
    except (ValueError, KeyError) as exc:
        report = dict(status='BLOCKED', reasons=[dict(code='TARGET_CONFIGURATION_INVALID')])
        global_reasons.append('TARGET_CONFIGURATION_INVALID')
    if report['status'] == 'BLOCKED':
        routing_reasons += ['UNSUPPORTED_ROUTING_GEOMETRY'] + [r['code'] for r in report['reasons'] if r.get('severity') == 'BLOCKED']
    if any(r['code'] == 'MIXED_REFERENCE_STRANDS_NO_COMMON_COPY_COORDINATES' for r in report['reasons']):
        native_reasons.append('MIXED_REFERENCE_STRANDS_NO_COMMON_COPY_COORDINATES')
    if contradictory_products(targets):
        global_reasons.append('CONTRADICTORY_EXACT_PRODUCT_DEFINITIONS')
    # All target-level options, not only spacer/extension, must be shared.
    shared = [field for field in list(FIELDS.values())[2:] if field != 'prime_edited_sequence']
    if any(len({getattr(t, field) for t in targets}) != 1 for field in shared):
        native_reasons.append('TARGET_BACKEND_CONFIGURATION_DIFFERS')
    try:
        preflight_guides(targets)
    except BackendError as exc:
        native_reasons.append(exc.code)
    paths = None
    try:
        # Input verification and the pinned-backend merge gate are native
        # preconditions. Only their failure invalidates the prepared input.
        verified = verify_analysis_output(Path(analysis_root))
        sample = verified.manifest['samples'][sample_id]
        inventory(verified.root / 'analysis_manifest.json', artifacts, 'prepared/analysis_manifest.json')
        paths = [verified.root / sample['files'][f'r{m}']['path'] for m in (1, 2)]
        merge_reasons = backend_merge_reason_counts(paths, targets)
    except (OSError, ValueError, KeyError, TypeError):
        global_reasons.append('PREPARED_INPUT_VERIFICATION_FAILED')
        paths = None
    if paths is not None:
        if advanced and exact_requested:
            # Raw-pair reconstruction is a parallel independent measurement; its
            # failure withholds total_precise_pe only (R3-02).
            try:
                with supplement_time():
                    products = prepared_products(paths, targets)
                if products.classification_input_reads != sample['pairs']:
                    raise ValueError('prepared classification count mismatch')
            except Exception as exc:  # noqa: BLE001
                products = None
                supplementary_failures['prepared_products'] = supplementary_failure(exc, 'prepared_products')
                exact_reasons.append('RAW_PAIR_CLASSIFICATION_FAILED')
            if products is not None and products.contradictory_state:
                # Observed WT/PE identity collision implies contradictory definitions,
                # which contradictory_products() already blocks in both profiles.
                global_reasons.append('CONTRADICTORY_EXACT_CLASSIFICATION')
            try:
                with supplement_time():
                    observability['target'] = population_observability(paths, targets)
                if observability['target']['backend_reason_counts'] != merge_reasons:
                    raise ValueError('observability merge gate disagrees with length-only native gate')
            except Exception as exc:  # noqa: BLE001
                supplementary_failures['population_observability'] = supplementary_failure(exc, 'population_observability')
                observability['target'] = dict(status='SUPPLEMENTARY_FAILED', backend_reason_counts=merge_reasons,
                                               reason_codes=['OBSERVABILITY_ANALYSIS_FAILED'])
                exact_reasons.append('OBSERVABILITY_ANALYSIS_FAILED')
        else:
            observability['target'] = dict(status='NOT_REQUESTED', backend_reason_counts=merge_reasons)
        native_reasons.extend(merge_reasons)
    population = digest(dict(prepared=verified.manifest_sha256 if verified else None,
                             sample=sample_id, target=definitions_hash, scope='target_all_prepared'))
    count = sample['pairs'] if sample else None
    if empty_negative_control:
        if count != 0:
            raise ValueError('empty control requires verified zero prepared pairs')
        global_reasons.append('EMPTY_NEGATIVE_CONTROL')
    product_evidence={}
    def unavailable_evidence(key, pop_id, size, scope, reasons):
        return ProductEvidence(population_id=pop_id,population_scope=scope,copy_id=None if key=='target' else key,
            assessment_stage='prepared_pairs' if key=='target' else 'backend_aligned_products',
            source_input_reads=size,classification_input_reads=0,targets=[t.model_dump() for t in targets],
            products=[],blocking_reasons=sorted(set(reasons or ['PRODUCT_EVIDENCE_UNAVAILABLE'])))
    if products is not None:
        try:
            with supplement_time():
                product_evidence['target']=prepared_evidence(paths,targets,population_id=population,
                    population_scope='target_all_prepared',copy_id=None,source_input_reads=count)
            product_evidence['target'].blocking_reasons=sorted(set(product_evidence['target'].blocking_reasons+global_reasons))
        except Exception as exc:  # noqa: BLE001
            supplementary_failures['prepared_evidence']=supplementary_failure(exc,'prepared_evidence')
            product_evidence['target']=unavailable_evidence('target',population,count,'target_all_prepared',
                                                            global_reasons+['RAW_PAIR_PRODUCT_EVIDENCE_FAILED'])
    else:product_evidence['target']=unavailable_evidence('target',population,count,'target_all_prepared',global_reasons+exact_reasons)
    anchor_metrics, anchor_failures = {}, {}
    native_preconditions = global_reasons + native_reasons + runtime_reasons
    if verified and sample and sample['pairs'] and not runtime_reasons:
        for target in targets:
            try:
                plan = native_reference(target)
                if plan.error:
                    raise GateError(plan.error)
                root = Path(comparator_root) / target.copy_name
                if not root.exists():
                    raise GateError('MISSING_ANCHOR_RESULT')
                anchor_supplementary = {}
                parsed, _ = load_backend(root, target, sample, 'analysis_manifest_sha256',
                                          verified.manifest_sha256, runtime_digest, artifacts,
                                          'anchors/' + target.copy_name, comparator=True,
                                          supplementary=anchor_supplementary,
                                          # Anchor products are only a reconciliation diagnostic.
                                          products_requested=advanced and exact_requested, exact_requested=exact_requested)
                for computation, failure in anchor_supplementary.items():
                    supplementary_failures[f'anchors/{target.copy_name}/{computation}'] = failure
                anchor_metrics[target.copy_name] = parsed
            except GateError as exc:
                anchor_failures[target.copy_name] = exc.code
            except (OSError, ValueError, KeyError, TypeError) as exc:
                anchor_failures[target.copy_name] = backend_failure_code(exc)
    native_reasons.extend(anchor_failures.values())
    try:
        comparison = (dict(status='BLOCKED', reasons=[], anchor_invariant=False, anchors={},
                           skipped_reason_codes=sorted(set(native_preconditions))) if native_preconditions
                      else evaluate_anchors(targets, anchor_metrics))
    except (ValueError, KeyError, TypeError):
        comparison = dict(status='BLOCKED', reasons=['COMPARATOR_NOT_QUALIFIED'], anchor_invariant=False, anchors={})
    if anchor_failures and 'MISSING_ANCHOR_RESULT' not in anchor_failures.values():
        comparison['reasons'] = [r for r in comparison['reasons'] if r != 'MISSING_ANCHOR_RESULT']
    native_reasons.extend(comparison['reasons'])
    for target in targets:
        if target.copy_name in anchor_metrics:
            native_reasons.extend(window_reasons(anchor_metrics[target.copy_name], target))
    # One common integer tuple, only after complete empirical equality; no averaging.
    common = (next(iter(anchor_metrics.values()))['native']
              if comparison['anchor_invariant'] and not native_reasons else None)
    if common and not comparison.get('partition_common'):
        common={**common,**{k:None for k in ('ordinary_classified_aligned_reads','ambiguous_aligned_reads','discarded_aligned_reads')}}
    target_native = metric('target_crispresso_native_pe', 'native', 'target_all_prepared', population, count,
                           reasons=global_reasons + native_reasons + runtime_reasons, native=common)
    target_exact = metric('total_precise_pe', 'precise', 'target_all_prepared', population, count,
                          reasons=global_reasons + exact_reasons, native=common, products=products)
    if not copy_enabled:
        routing_reasons.append(NOT_REQUESTED)
    elif routing_root is None:
        routing_reasons.append('COPY_COHORT_UNAVAILABLE')
    elif not global_reasons and not routing_reasons:
        try:
            raw = read_json(Path(routing_root) / 'routing_manifest.json')
            if not isinstance(raw, dict) or raw.get('policy_identity') != policy_identity(RoutingPolicy()):
                raise GateError('STALE_OR_UNQUALIFIED_ROUTING_POLICY')
            routing = verify_routing_output(Path(routing_root))
            if (routing['analysis_manifest_sha256'] != verified.manifest_sha256 or routing['sample_id'] != sample_id
                    or digest(sorted(routing['targets'], key=lambda t: t['copy_name'])) != definitions_hash):
                raise GateError('ROUTED_INPUT_LINEAGE_MISMATCH')
            route_hash = sha256_file(Path(routing_root) / 'routing_manifest.json')
            for name in ('routing_manifest.json', 'routing_ledger.jsonl', 'geometry.json'):
                inventory(Path(routing_root) / name, artifacts, 'routing/' + name)
        except GateError as exc:
            routing, route_hash = None, None
            routing_reasons.append(exc.code)
        except (OSError, ValueError, KeyError, TypeError):
            routing, route_hash = None, None
            routing_reasons.append('ROUTED_HANDOFF_VERIFICATION_FAILED')
    copies = {}
    copy_windows = {}
    extension_alleles = {}
    for target in targets:
        copy = target.copy_name
        # Standard profile: copy measurements are not requested; routing-geometry
        # and per-copy reference diagnostics stay in anchor/geometry evidence.
        reasons = global_reasons + (routing_reasons if copy_enabled else [NOT_REQUESTED]) + runtime_reasons
        if routing:
            reasons = reasons + routing['copy_routing_eligibility']['reason_codes'][copy]
        cohort = routing['cohorts'][copy] if routing else None
        size = cohort['pairs'] if cohort else None
        pop_id = digest(dict(prepared_population=population, routing=route_hash, copy=copy, scope='confident_copy'))
        parsed, copy_products = None, None
        reference = report.get('copies', {}).get(copy, {}).get('native_reference', {})
        error = reference.get('native_error')
        if error and copy_enabled: reasons = reasons + [error]
        exact_observability_reasons=[]
        copy_supplementary = {}
        if cohort and size:
            paths=[Path(routing_root)/cohort['files'][f'r{m}']['path'] for m in (1,2)]
            copy_merge=backend_merge_reason_counts(paths,[target])
            if exact_requested:
                try:
                    observability[copy]=population_observability(paths,[target])
                    if observability[copy]['backend_reason_counts'] != copy_merge:
                        raise ValueError('observability merge gate disagrees with length-only native gate')
                    exact_observability_reasons=list(observability[copy]['exact_reason_counts'])+list(observability[copy]['reconstruction_ambiguity_reason_counts'])
                except Exception as exc:  # noqa: BLE001
                    copy_supplementary['population_observability']=supplementary_failure(exc,'population_observability')
                    observability[copy]=dict(status='SUPPLEMENTARY_FAILED',backend_reason_counts=copy_merge,
                                             reason_codes=['OBSERVABILITY_ANALYSIS_FAILED'])
                    exact_observability_reasons=['OBSERVABILITY_ANALYSIS_FAILED']
            else:
                observability[copy] = dict(status='NOT_REQUESTED', backend_reason_counts=copy_merge)
            reasons=reasons+list(copy_merge)
        if cohort and not size:
            reasons = reasons + ['COPY_COHORT_UNAVAILABLE']
        extension = reference.get('extension_match', {})
        if exact_requested and copy_enabled and extension.get('status') == 'copy_polymorphism':
            blocked = set(reasons + exact_observability_reasons) - {error}
            if not cohort or not size: blocked.add('COPY_COHORT_UNAVAILABLE')
            result = dict(status='NOT_ASSESSABLE', reason_codes=sorted(blocked), extension=extension)
            if not blocked:
                ext_root = Path(comparator_root).parent/'extension_alleles'/copy
                if not ext_root.exists():
                    result['reason_codes'] = ['MISSING_EXTENSION_ALLELE_RUN']
                else:
                    try:
                        result = read_extension(ext_root, target, extension, cohort, route_hash, runtime_digest)
                        for path in result['artifacts']:
                            inventory(ext_root/path, artifacts, f'extension_alleles/{copy}/{path}')
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        result['reason_codes'] = ['INVALID_EXTENSION_ALLELE_RUN']
                        result['detail'] = str(exc)
            extension_alleles[copy] = result
        if not reasons and cohort:
            try:
                root = (copy_roots or {}).get(copy)
                if root is None:
                    raise GateError('MISSING_INCOMPLETE_BACKEND_METRICS')
                parsed, copy_products = load_backend(root, target, cohort, 'routing_manifest_sha256',
                                                     route_hash, runtime_digest, artifacts, 'copies/' + copy,
                                                     comparator=False, supplementary=copy_supplementary,
                                                     products_requested=exact_requested, exact_requested=exact_requested)
            except GateError as exc:
                reasons = reasons + [exc.code]
            except (OSError, ValueError, KeyError, TypeError) as exc:
                reasons = reasons + [backend_failure_code(exc)]
        if parsed and 'window_audit' in parsed:
            copy_windows[copy] = parsed['window_audit']
        attrs = parsed['native'] if parsed else None
        windows = window_reasons(parsed, target) if parsed else []
        product_failures = sorted({f['reason_code'] for k, f in copy_supplementary.items()
                                   if k in ('aligned_products', 'aligned_product_reconciliation', 'exact_haplotypes')})
        for computation, failure in copy_supplementary.items():
            supplementary_failures[f'copies/{copy}/{computation}'] = failure
        native = metric(copy + '_crispresso_native_pe', 'native', 'confident_copy', pop_id, size,
                        copy=copy, reasons=reasons + windows, native=attrs)
        precise = metric(copy + '_precise_pe', 'precise', 'confident_copy', pop_id, size,
                         copy=copy, reasons=(reasons+exact_observability_reasons+product_failures if exact_requested else disabled),
                         native=attrs, products=copy_products)
        copies[copy] = CopyMetrics(copy_id=copy, copy_metric_status=combined_status([native, precise]),
                                  native=native, precise=precise)
        if exact_requested and parsed and not reasons and not exact_observability_reasons and not product_failures:
            try:
                product_evidence[copy]=aligned_evidence(Path(root)/'output/CRISPResso_on_confident',target,targets=targets,
                    population_id=pop_id,population_scope='confident_copy',copy_id=copy,source_input_reads=size)
            except Exception as exc:  # noqa: BLE001
                supplementary_failures[f'copies/{copy}/aligned_evidence']=supplementary_failure(exc,'aligned_evidence')
                product_evidence[copy]=unavailable_evidence(copy,pop_id,size,'confident_copy',['ALIGNED_PRODUCT_EVIDENCE_FAILED'])
        else:
            product_evidence[copy]=unavailable_evidence(copy,pop_id,size,'confident_copy',
                reasons+exact_observability_reasons+product_failures if exact_requested else disabled)
    records = [target_native, target_exact, *(r for c in copies.values() for r in (c.native, c.precise))]
    assigned = sum(v['pairs'] for c, v in routing['cohorts'].items() if c != 'quarantine') if routing else None
    quarantine = routing['cohorts']['quarantine']['pairs'] if routing else None
    return MetricResult(target_id=targets[0].target_name, sample_id=sample_id, analysis_id=analysis_id,
        provenance=Provenance(software=software_provenance(), prepared_manifest_sha256=verified.manifest_sha256 if verified else None,
            prepared_sample=sample, target_definitions_sha256=definitions_hash, routing_manifest_sha256=route_hash,
            routing_policy_identity=routing['policy_identity'] if routing else None, crispresso_version='2.3.4',
            runtime_digest=runtime_digest, artifacts=artifacts),
        eligibility=Eligibility(target_metric_status=combined_status([target_native, target_exact]),
            routing_geometry_status=report['status'], comparator_status=target_native.status,
            anchor_invariant=comparison['anchor_invariant'],
            block_reason_codes=sorted({reason for r in records for reason in r.reason_codes})),
        target_metrics=TargetMetrics(target_crispresso_native_pe=target_native, total_precise_pe=target_exact),
        copies=copies, anchor_evidence=dict(comparison=comparison, failures=anchor_failures, backend_metrics=anchor_metrics,observability=observability, **({'copy_windows':copy_windows} if copy_windows else {}),
                             **({'copy_routing_eligibility':routing['copy_routing_eligibility']} if routing else {}),
                             **({'extension_alleles':extension_alleles} if extension_alleles else {}),
                             **({'supplementary_failures':supplementary_failures} if supplementary_failures else {}),
                             **({'exact_requested':False} if not exact_requested else {}),
                             **({'analysis_profile':analysis_profile} if not advanced else {})),
        product_evidence=product_evidence,
        derived_metrics={key:reaggregate(evidence,tolerance_policies) for key,evidence in product_evidence.items()} if tolerance_policies else {},
        qc=QC(prepared_input_reads=count, routing_assigned_reads=assigned, routing_quarantined_reads=quarantine,
            routing_quarantine_fraction=Ratio(numerator=quarantine, denominator=count) if quarantine is not None else None,
            routing_quarantine_reasons={k:v for k,v in routing['categories'].items() if k != 'ASSIGNED_COPY'} if routing else {},
            target_backend_input_reads=common['backend_input_reads'] if common else None,
            target_backend_aligned_reads=common['aligned_reads'] if common else None,
            target_backend_unaligned_reads=common['unaligned_reads'] if common else None,
            target_backend_unaligned_fraction=Ratio(numerator=common['unaligned_reads'], denominator=common['reads_after_preprocessing']) if common else None,
            exact_assessable_reads=products.exact_wt+products.exact_pe if products else None,
            exact_product_exclusions=products.denominator_exclusions if products else None,
            per_copy_confident_counts={c:v['pairs'] for c,v in routing['cohorts'].items() if c!='quarantine'} if routing else {},
            limitations=LIMITATIONS))


def run_metrics(*, analysis_root, sample_id, targets, analysis_id, output, core,
                routing_root=None, runtime_digest=RUNTIME_DIGEST, tolerance_policies=None,
                analysis_profile='advanced', exact_requested=True, chromosome_requested=True):
    """Execute conventional all-read anchors and verified copy Core; publish M4 JSON.

    Routing must already exist. Unsupported/missing copies stay explicit in the
    result. Execution failures never create a numeric zero. No resume/overwrite.
    The standard profile executes only the native all-read comparator anchors
    (and, for multi-copy targets, the conventional WT-reference panel, or for
    two-substitution targets, the CRISPResso aligned-site run); copy Core,
    extension and raw-pair two-site analyses are not executed.
    """
    if analysis_profile not in PROFILES:
        raise ValueError('analysis_profile must be advanced or standard')
    if analysis_profile == 'standard' and (routing_root is not None or tolerance_policies):
        raise ValueError('standard profile does not accept routing or tolerance-policy inputs')
    targets = [Target.model_validate(t.model_dump() if isinstance(t, Target) else t) for t in targets]
    tolerance_policies=prepare_policies(tolerance_policies,targets)
    output = Path(output).absolute()
    if output.exists():
        raise ValueError('M4 output must be new')
    output.mkdir(parents=True)
    runtime = {'image_digest': runtime_digest}
    # Pre-collection establishes all fail-closed input/geometry/configuration gates.
    initial = collect_metrics(analysis_root=analysis_root, sample_id=sample_id, targets=targets,
        analysis_id=analysis_id, comparator_root=output/'comparator', routing_root=routing_root,
        runtime_digest=runtime_digest, analysis_profile=analysis_profile, exact_requested=exact_requested,
        chromosome_requested=chromosome_requested)
    failures = {}
    def record_unstarted_failure(root, exc):
        # Preserve failures before a runner creates its execution manifest.
        # Existing completed/failed execution evidence must never be replaced.
        path = root/'execution.json'
        if not path.exists():
            root.mkdir(parents=True, exist_ok=True)
            with path.open('x') as handle:
                json.dump(dict(status='not_started', return_code=None,
                               reason_code=backend_failure_code(exc), error=str(exc)), handle, indent=2)
                handle.write('\n')
    # Native analysis uses the complete verified prepared population. Supplementary
    # observability, exact reconstruction, and copy routing cannot select its inputs.
    if (initial.qc.prepared_input_reads and runtime_digest == RUNTIME_DIGEST
            and any(native_reference(t).error is None for t in targets)):
        try:
            by_copy = {t.copy_name: t for t in targets}
            comparison = run_comparator(analysis_root, sample_id, targets, output/'comparator', core, runtime_identity=runtime, **({} if exact_requested else {'exact_requested':False}))
            unexpected_anchors = {c: code for c, code in comparison['anchor_failures'].items()
                                  if native_reference(by_copy[c]).error is None}
            if unexpected_anchors:
                failures['anchors'] = unexpected_anchors
        except (OSError, ValueError, KeyError, TypeError, BackendError) as exc:
            failures['comparator'] = str(exc)
            for target in targets:
                record_unstarted_failure(output/'comparator'/target.copy_name, exc)
    copy_roots = {}
    for copy, row in initial.copies.items():
        if row.native.reason_codes == ['MISSING_INCOMPLETE_BACKEND_METRICS']:
            copy_roots[copy] = output/'copies'/copy
            try:
                run_confident_core(Path(routing_root), copy, copy_roots[copy], core, runtime_identity=runtime, **({} if exact_requested else {'exact_requested':False}))
            except (OSError, ValueError, KeyError, TypeError, BackendError) as exc:
                failures[copy] = str(exc)
                record_unstarted_failure(copy_roots[copy], exc)
    for target in targets:
        row = initial.anchor_evidence.get('extension_alleles', {}).get(target.copy_name, {})
        if row.get('reason_codes') == ['MISSING_EXTENSION_ALLELE_RUN']:
            cohort = read_json(Path(routing_root)/'routing_manifest.json')['cohorts'][target.copy_name]
            try:
                run_extension(output/'extension_alleles'/target.copy_name, target, row['extension'],
                              cohort, routing_root, core, runtime_digest)
            except (OSError, ValueError, KeyError, TypeError, BackendError) as exc:
                failures['extension_alleles/'+target.copy_name] = str(exc)
    result = collect_metrics(analysis_root=analysis_root, sample_id=sample_id, targets=targets,
        analysis_id=analysis_id, comparator_root=output/'comparator', routing_root=routing_root,
        copy_roots=copy_roots, runtime_digest=runtime_digest, analysis_profile=analysis_profile, exact_requested=exact_requested,
        chromosome_requested=chromosome_requested)
    if tolerance_policies:
        result.derived_metrics={key:reaggregate(evidence,tolerance_policies) for key,evidence in result.product_evidence.items()}
    (output/'execution_failures.json').write_text(json.dumps(failures, indent=2)+'\n')
    from peanalyzer.workflow_sites import two_substitutions, write_aligned_workflow_sites, write_workflow_sites
    from peanalyzer.metrics.models import Artifact
    if (analysis_profile == 'advanced' and exact_requested) or two_substitutions(targets):
        before = {path.name for path in output.iterdir()}
        try:
            if analysis_profile == 'advanced' and exact_requested:
                write_workflow_sites(analysis_root=analysis_root, sample_id=sample_id, targets=targets, output=output,
                                     core=core, runtime_digest=runtime_digest,
                                     canonical_record=result.target_metrics.total_precise_pe, m4_result=result)
            else:
                write_aligned_workflow_sites(analysis_root=analysis_root, sample_id=sample_id, targets=targets,
                                             output=output, core=core, runtime_digest=runtime_digest,
                                             canonical_record=result.target_metrics.total_precise_pe, m4_result=result)
        except Exception as exc:  # noqa: BLE001 - supplementary two-site analysis (R3-02)
            # Remove only this call's unbound partial site documents; a completed
            # native core_sites execution directory is retained as evidence.
            for path in output.iterdir():
                if path.name not in before and path.is_file():
                    path.unlink()
            result.anchor_evidence.setdefault('supplementary_failures', {})['intended_sites'] = (
                supplementary_failure(exc, 'intended_sites'))
    if (len(targets) > 1 and initial.qc.prepared_input_reads and core.version == '2.3.4'
            and runtime_digest == RUNTIME_DIGEST and not (output/'core_sites/CRISPResso_on_sites/CRISPResso2_info.json').exists()):
        from peanalyzer.backend.conventional import run_conventional_panel
        run_conventional_panel(verify_analysis_output(Path(analysis_root)), sample_id, targets, core,
                               runtime_digest, output/'multi_wt')
    sites_file = output / 'intended_sites.json'
    if sites_file.exists():
        result.provenance.artifacts[sites_file.name] = Artifact(sha256=sha256_file(sites_file),
                                                              size_bytes=sites_file.stat().st_size)
    # Exclusive publication binds all scientific inputs, including supplementary site measurements.
    with (output/'result.json').open('x') as handle:
        handle.write(result.model_dump_json(indent=2)+'\n')
    return result
