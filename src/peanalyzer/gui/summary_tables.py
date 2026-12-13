"""Presentation only. Select stored target observations, never pool native runs."""
from collections import defaultdict
import json

from peanalyzer.gui.scientific_workbook import scientific_sheets
from peanalyzer.measurement_exports import COLUMNS
from peanalyzer.schemas import biological_role

NATIVE = 'target_crispresso_native_pe'
EXACT = 'total_precise_pe'
PE_LABEL = 'CRISPResso Prime-edited reference %'
EXACT_LABEL = 'Independent Exact PE %'
INDEL_LABEL = 'Indel %'
INDEL_DETAIL = {
    'insertion_containing_fraction': 'Insertion-containing %',
    'deletion_containing_fraction': 'Deletion-containing %',
    'insertion_and_deletion_containing_fraction': 'Insertion and deletion %',
}
IDENTITY = ['Sample name', 'Barcode', 'Target', 'Treatment', 'Sample role', 'Analysis profile']
CONTEXT = ['Status', 'QC and eligibility', 'Prepared pairs', 'Native aligned reads', 'Runtime']
PE_HEADERS = IDENTITY + [PE_LABEL, 'Prime-edited reads (numerator)', 'Aligned denominator'] + CONTEXT
INDEL_HEADERS = IDENTITY + [INDEL_LABEL, 'Indel numerator', 'Assessable denominator'] + CONTEXT + [
    *INDEL_DETAIL.values(), 'Window (0-based inclusive)', 'Overlapping categories']
SUPPLEMENT = 'Independent measurements'
SUPPLEMENT_HEADERS = ['Sample name', 'Barcode', 'Target', EXACT_LABEL, 'Numerator', 'Denominator',
                      'Prepared pairs', 'Eligible / prepared', 'Excluded pairs', 'Status', 'Reasons',
                      'Interpretation']


def status(o):
    if o is None:
        return 'Missing result'
    if 'ADVANCED_ANALYSIS_NOT_REQUESTED' in getattr(o, 'reasons', ()):
        return 'Not requested'
    return o.status


def values(o):
    if status(o) != 'REPORTABLE' or None in (o.fraction, o.numerator, o.denominator):
        return None, None, None
    return float(o.fraction), str(o.numerator), str(o.denominator)


def evidence(o, key):
    return next((f.value for f in getattr(o, 'evidence', ()) if f.name == key), None)


def window_text(view, barcode, target):
    for detail in getattr(view, 'nuclease', ()):
        if (detail.sample_id, detail.target) == (barcode, target):
            window = {f.name: json.loads(f.value) for f in detail.window if f.value is not None}
            return ' '.join(str(window[k]) for k in ('selected_window', 'coordinates') if window.get(k)) or None
    # Multi-copy results store the per-reference windows in the combined evidence panel.
    for p in getattr(view, 'scientific_panels', ()):
        if (p.sample_id, p.target, p.population) == (barcode, target, 'Combined target'):
            coords = [f"{f.name.split(' · ')[-2]} {f.value}" for f in p.evidence
                      if f.name.startswith('Window coordinates by reference · ') and f.name.endswith(' · coordinates')]
            if coords:
                return ', '.join(coords)
    return None


def supplement(identity, o, prepared):
    fraction, n, d = values(o)
    eligible = excluded = None
    # Coverage is meaningful only for the corresponding full prepared population.
    if (getattr(o, 'population_scope', None) == 'target_all_prepared' and prepared is not None
            and evidence(o, 'population_input_reads') == prepared and d is not None
            and 0 <= int(d) <= int(prepared) and int(prepared) > 0):
        eligible = int(d) / int(prepared)
        excluded = str(int(prepared) - int(d))
    return identity[:3] + [fraction, n, d, prepared, eligible, excluded, status(o),
        ', '.join(getattr(o, 'reasons', ())) or None,
        'Supplementary only. Check eligible / prepared before interpreting this selected subset.']


def result_rows(view, samples):
    pe = view.mode == 'precise_edit'
    observations = defaultdict(dict)
    catalog = defaultdict(list)
    for o in view.observations:
        if (o.copy_name is not None or o.routing_conditioned or getattr(o, 'policy_id', None) is not None
                or getattr(o, 'population_scope', 'target_all_prepared') != 'target_all_prepared'):
            continue
        if o.metric_name not in (NATIVE, EXACT, 'indel_fraction', *INDEL_DETAIL):
            continue
        metrics = observations[o.sample_id, o.target]
        if o.metric_name in metrics:
            raise ValueError('Multiple target observations for one sample and metric')
        metrics[o.metric_name] = o
    for r in getattr(view, 'measurement_rows', ()):
        if r.population == 'all_prepared_pairs':
            catalog[r.sample_id, r.target].append(r)

    for s in samples:
        barcode = s['barcode_id']
        role = s.get('sample_role', 'experimental')
        for target in view.targets:
            identity = [s['sample_name'], barcode, target, s.get('treatment') or None, role,
                        getattr(view, 'analysis_profile', 'advanced')]
            metrics = observations[barcode, target]
            primary = metrics.get(NATIVE if pe else 'indel_fraction')
            exact = metrics.get(EXACT)
            rows = catalog[barcode, target]
            depth = next((r for r in rows if r.measurement == 'Prepared read depth'), None)
            prepared = depth.integer_count if depth else evidence(primary, 'population_input_reads')
            if prepared is None:
                prepared = evidence(exact, 'population_input_reads')
            # Only the primary run(s). Never sum anchors or borrow counts from copy cohorts.
            if pe:
                native = [r for r in rows if (r.native_execution_id or '').startswith('comparator/')]
            else:
                native = [r for r in rows if r.native_execution_id in ('native_panel', 'single_reference')]
            aligned = {r.integer_count for r in native if r.measurement == 'aligned_reads'}
            aligned_count = evidence(primary, 'aligned_reads') if not aligned else None
            if len(aligned) == 1:
                aligned_count = next(iter(aligned))
            runtime = sorted({r.runtime_identity_status for r in native if r.runtime_identity_status})
            warnings = list(getattr(primary, 'reasons', ()))
            if not biological_role(role):
                warnings.insert(0, 'QC only')
            if depth and depth.eligibility != 'MEETS_MINIMUM':
                warnings.append('Prepared depth ' + depth.eligibility)
            if len(aligned) > 1:
                warnings.append('Aligned counts differ by reference')
            if any('FAILED' in (r.execution_status, r.extraction_status, r.recount_status) for r in native):
                warnings.append('Native analysis or extraction failed')
            if runtime and runtime != ['VERIFIED']:
                warnings.extend(['UNQUALIFIED_RUNTIME', 'see Original CRISPResso2'])
            elif not runtime:
                warnings.append('Runtime evidence unavailable')
            if status(primary) != 'REPORTABLE' and not getattr(primary, 'reasons', ()):
                warnings.append('See detailed QC')
            for r in native:
                if r.measurement == 'Prime-edited reference fraction' and r.eligibility != 'REPORTABLE':
                    warnings.extend([r.eligibility, *r.reasons])
            row = identity + list(values(primary)) + [status(primary), ', '.join(dict.fromkeys(warnings)) or None,
                                                      prepared, aligned_count, ', '.join(runtime) or 'Unknown']
            if not pe:
                for key in INDEL_DETAIL:
                    detail = metrics.get(key)
                    same_population = detail and primary and detail.population_id == primary.population_id
                    row.append(values(detail)[0] if same_population and status(primary) == 'REPORTABLE' else None)
                row.extend([window_text(view, barcode, target), 'Insertion and deletion can overlap. Do not add.'])
            yield row, supplement(identity, exact, prepared) if pe else None


def tables(view, samples, definitions):
    pe = view.mode == 'precise_edit'
    summary = [PE_HEADERS if pe else INDEL_HEADERS]
    exact = [SUPPLEMENT_HEADERS]
    for row, extra in result_rows(view, samples):
        summary.append(row)
        if extra:
            exact.append(extra)
    sheets = {'Summary': (summary, {7} if pe else {7, 15, 16, 17}), 'Definitions': (definitions, set())}
    details = scientific_sheets(view)
    if pe:
        # Keep every source field alongside the concise supplementary panel.
        original = details.get(SUPPLEMENT, ([COLUMNS], set()))[0]
        remaining = []
        source_rows = {}
        for record in original[1:]:
            fields = dict(zip(COLUMNS, record))
            key = fields['sample_id'], fields['target']
            if fields['measurement'] == EXACT and fields['copy'] is None and key not in source_rows:
                source_rows[key] = list(record)
            else:
                remaining.append(record)
        rows = [SUPPLEMENT_HEADERS + list(COLUMNS)]
        for panel in exact[1:]:
            rows.append(panel + source_rows.pop((panel[1], panel[2]), [None] * len(COLUMNS)))
        for record in [*source_rows.values(), *remaining]:
            sid = record[COLUMNS.index('sample_id')]
            target = record[COLUMNS.index('target')]
            rows.append([None, sid, target] + [None] * (len(SUPPLEMENT_HEADERS) - 3) + list(record))
        details[SUPPLEMENT] = (rows, {4, 8, len(SUPPLEMENT_HEADERS) + COLUMNS.index('fraction') + 1})
    # Keep stored identifiers and statistics while making their source explicit.
    for title, index in [('Biological summaries', 3), ('Statistical contrasts', 2), ('Control and technical QC', 5)]:
        if title in details:
            rows, percentages = details[title]
            labels = {NATIVE: PE_LABEL, EXACT: EXACT_LABEL + ' (supplementary)', 'indel_fraction': INDEL_LABEL}
            body = sorted(rows[1:], key=lambda r: r[index] != (NATIVE if pe else 'indel_fraction'))
            details[title] = ([(*rows[0], 'Measurement label')] +
                              [(*r, labels.get(r[index], r[index])) for r in body], percentages)
    sheets.update(details)
    return sheets
