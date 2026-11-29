"""The M4 precise-edit record owns canonical whole-product eligibility."""
import json

CONTRACT = 'm4-total-precise-pe-v1'


def canonical_site_metric(record):
    n, d = record.numerator, record.denominator
    return dict(numerator=n, denominator=d, fraction=n / d if d is not None else None,
                status=record.status, reason_codes=list(record.reason_codes),
                population_id=record.population_id, metric_name=record.metric_name)


def copy_site_block_reasons(m4_result, copy):
    if m4_result is None:
        return []
    reasons = []
    if getattr(getattr(m4_result, 'eligibility', None), 'routing_geometry_status', None) == 'BLOCKED':
        copy_rec = getattr(getattr(m4_result, 'copies', {}).get(copy), 'precise', None)
        if copy_rec is not None:
            reasons.extend(r for r in copy_rec.reason_codes
                           if r not in ('MISSING_INCOMPLETE_BACKEND_METRICS', 'COPY_COHORT_UNAVAILABLE'))
        if not reasons:
            reasons.append('UNSUPPORTED_ROUTING_GEOMETRY')
    routing_gate = getattr(m4_result, 'anchor_evidence', {}).get('copy_routing_eligibility', {})
    reasons.extend(routing_gate.get('reason_codes', {}).get(copy, ()))
    return sorted(set(reasons))


def copy_site_eligibility(m4_result):
    if m4_result is None:
        return {}
    out = {}
    for copy in sorted(getattr(m4_result, 'copies', {})):
        reasons = copy_site_block_reasons(m4_result, copy)
        out[copy] = dict(status='BLOCKED' if reasons else 'ELIGIBLE', reason_codes=reasons)
    return out


def verify_canonical_binding(raw, record, *, required=False, m4_result=None):
    contract = raw.get('canonical_eligibility_contract')
    if contract is None and not required:
        return
    expected = canonical_site_metric(record)
    if (contract != CONTRACT or json.dumps(raw.get('exact_double_edit_fraction'), sort_keys=True) !=
            json.dumps(expected, sort_keys=True)):
        raise ValueError('Canonical two-site value or eligibility differs from target_metrics.total_precise_pe')
    if m4_result is not None and 'copy_eligibility' in raw:
        if raw['copy_eligibility'] != copy_site_eligibility(m4_result):
            raise ValueError('Copy two-site eligibility differs from M4 copy routing eligibility')
