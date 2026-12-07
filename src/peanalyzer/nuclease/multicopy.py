"""Join strict per-reference Core calls to one verified merged-read population."""
import ast
from collections import Counter, defaultdict
from itertools import combinations

from peanalyzer.schemas import reverse_complement

MECHANISM = 'conservative_flanking_markers_v1'
FLANK = 5


def sequence_key(sequence):
    return min(sequence, reverse_complement(sequence))


def check_panel(targets):
    if len({t.target_name for t in targets}) != 1 or len({t.copy_name for t in targets}) != len(targets):
        raise ValueError('NUCLEASE_PANEL_IDENTITY_MISMATCH')
    if len({(t.nuclease_profile, t.tigr_window) for t in targets}) != 1:
        raise ValueError('NUCLEASE_WINDOW_POLICY_MISMATCH: select one profile and window per comparison')


def _protected_span(target):
    protected = list(target.window['intervals'])
    if target.nuclease_profile:
        start = target.window['target_start']
        protected = [(start - 10, start + 27)]  # identical mask for W1-W4
    return protected, min(a for a, _ in protected), max(b for _, b in protected)


def _loci_with_pos(target):
    """Unique strand-independent 5+5 flanks with their 0-based reference position."""
    sequence = target.wt_sequence
    protected, _, _ = _protected_span(target)
    candidates = defaultdict(list)
    for pos in range(FLANK, len(sequence) - FLANK):
        word = sequence[pos-FLANK:pos+FLANK+1]
        reversed_word = reverse_complement(word)
        forward = word[:FLANK] + word[FLANK+1:]
        backward = reversed_word[:FLANK] + reversed_word[FLANK+1:]
        if forward == backward:
            continue
        context = min(forward, backward)
        usable = all(pos + FLANK < start or pos - FLANK > end for start, end in protected)
        candidates[context].append((word if forward == context else reversed_word, pos, usable))
    return {key: (rows[0][0], rows[0][1]) for key, rows in candidates.items() if len(rows) == 1 and rows[0][2]}


def _loci(target):
    """Unique strand-independent 5+5 flanks with exactly one intervening base."""
    return {key: val[0] for key, val in _loci_with_pos(target).items()}


def _detailed_marker_panel(targets):
    check_panel(targets)
    loci = {t.copy_name: _loci_with_pos(t) for t in targets}
    panel = []
    for left, right in combinations(sorted(loci), 2):
        sites = [(loci[left][k][0], loci[right][k][0], loci[left][k][1], loci[right][k][1])
                 for k in sorted(loci[left].keys() & loci[right])
                 if loci[left][k][0] != loci[right][k][0]]
        panel.append((left, right, sites))
    return panel


def marker_panel(targets):
    return [(left, right, [(a, b) for a, b, _, _ in sites])
            for left, right, sites in _detailed_marker_panel(targets)]


def assign_origin(sequence, names, panel):
    read_words = {sequence_key(sequence[i:i+2*FLANK+1]) for i in range(len(sequence)-2*FLANK)}
    candidates = set(names)
    for left, right, sites in panel:
        left_hits = sum(sequence_key(a) in read_words for a, _ in sites)
        right_hits = sum(sequence_key(b) in read_words for _, b in sites)
        if left_hits < 2 or right_hits:
            candidates.discard(left)
        if right_hits < 2 or left_hits:
            candidates.discard(right)
    return next(iter(candidates)) if len(candidates) == 1 else None


def local_window(target, *, legacy=False):
    """Concordance across unknown origins requires identical local WT context."""
    window = target.window
    intervals = window['intervals']
    origin = intervals[0][0]
    if legacy:
        start = max(0, origin - FLANK)
        end = min(len(target.wt_sequence), intervals[-1][1] + 1 + FLANK)
        return (tuple((a-origin, b-origin) for a,b in intervals), origin-start, target.wt_sequence[start:end])
    return tuple((a-origin, b-origin, a-max(0,a-FLANK), target.wt_sequence[max(0,a-FLANK):b+FLANK+1])
                 for a,b in intervals)


def window_exclusion(row, target, *, legacy=False):
    fields = row.authoritative_fields
    intervals = target.window['intervals']
    if legacy:
        intervals = [(intervals[0][0], intervals[-1][1])]
    positions = ast.literal_eval(fields['ref_positions'])
    aligned = fields['Aligned_Sequence']
    bases = [(p, b) for p, b in zip(positions, aligned) if p >= 0 and b != '-']
    known = [p for p,b in bases if b in 'ACGT']
    prev_ref = [None] * len(positions)
    next_ref = [None] * len(positions)
    last = None
    for idx, p in enumerate(positions):
        if p >= 0:
            last = p
        prev_ref[idx] = last
    last = None
    for idx in range(len(positions) - 1, -1, -1):
        if positions[idx] >= 0:
            last = positions[idx]
        next_ref[idx] = last
    for start, end in intervals:
        # At both ends require evidence bounding the reference interval. Gaps
        # bracketed by observed bases can carry native deletion evidence.
        if not known or min(known) > max(0,start-1) or max(known) < min(len(target.wt_sequence)-1,end+1):
            return 'WINDOW_BOUNDARY_UNOBSERVED'
        if any(b not in 'ACGT' for p,b in bases if start <= p <= end):
            return 'UNKNOWN_BASE_IN_SELECTED_INTERVAL'
        for idx, (p, b) in enumerate(zip(positions, aligned)):
            if p < 0 and b != '-' and b not in 'ACGT':
                lp, rp = prev_ref[idx], next_ref[idx]
                if (lp is not None and start <= lp <= end) or (rp is not None and start <= rp <= end):
                    return 'UNKNOWN_BASE_IN_SELECTED_INTERVAL'
    return None


def observable(row, target):
    return window_exclusion(row,target) is None


def event_signature(row, target):
    fields = row.authoritative_fields
    origin = target.window['intervals'][0][0]
    values = []
    for field in ('insertion_positions', 'deletion_positions', 'substitution_positions'):
        values.append(tuple(p-origin for p in ast.literal_eval(fields[field])))
    # Identical WT contexts can recur within an amplicon. The same positions in
    # the original molecule must support all references' concordant calls.
    aligned = fields['Aligned_Sequence']
    read = aligned.replace('-', '')
    reversed_read = read != sequence_key(read)
    selected = {p for a,b in target.window['intervals'] for p in range(a,b+1)}
    footprint = []
    index = 0
    for base, ref_pos in zip(aligned, ast.literal_eval(fields['ref_positions'])):
        if base != '-':
            if ref_pos in selected:
                footprint.append(len(read)-1-index if reversed_read else index)
            index += 1
    return (row.n_inserted,row.n_deleted,row.n_mutated,*values,fields['substitution_values'],tuple(footprint))


def calculate(targets, reference_runs, merged_counts, *, legacy=False, exclusion_counts=None):
    from peanalyzer.nuclease.models import PopulationMetrics

    names = sorted(reference_runs)
    by_name = {t.copy_name: t for t in targets}
    detailed = _detailed_marker_panel(targets)
    panel = [(left, right, [(a, b) for a, b, _, _ in sites]) for left, right, sites in detailed]
    copy_blocked = {name: set() for name in names}
    combined_blocked = set()
    if not legacy:
        for left, right, sites in detailed:
            _, l_lo, l_hi = _protected_span(by_name[left])
            _, r_lo, r_hi = _protected_span(by_name[right])
            has_up = any(lp + FLANK < l_lo and rp + FLANK < r_lo for _, _, lp, rp in sites)
            has_down = any(lp - FLANK > l_hi and rp - FLANK > r_hi for _, _, lp, rp in sites)
            if len(sites) < 2 or not (has_up and has_down):
                copy_blocked[left].add('EDIT_NOT_FLANKED_BY_COPY_DIAGNOSTICS')
                copy_blocked[right].add('EDIT_NOT_FLANKED_BY_COPY_DIAGNOSTICS')
    shared_window = len({local_window(t,legacy=legacy) for t in targets}) == 1
    by_sequence = defaultdict(dict)
    for name,run in reference_runs.items():
        for row in run.alleles:
            seq = sequence_key(row.authoritative_fields['Aligned_Sequence'].replace('-', ''))
            by_sequence[seq].setdefault(name, []).append(row)
    if not by_sequence.keys() <= merged_counts.keys():
        raise ValueError('NUCLEASE_ALLELE_OUTSIDE_MERGED_POPULATION')
    confident = Counter(dict.fromkeys(names, 0))
    accepted = {name: [] for name in names}
    combined = []
    ambiguous = unaligned = unavailable = ambiguous_accepted = 0
    for seq,count in sorted(merged_counts.items()):
        if seq != sequence_key(seq) or not seq or set(seq) - set('ACGTN') or count < 1:
            raise ValueError('NUCLEASE_INVALID_MERGED_POPULATION')
        hits = by_sequence.get(seq, {})
        if not hits:
            unaligned += count
            continue
        for rows in hits.values():
            if sum(row.reads for row in rows) != count:
                raise ValueError('NUCLEASE_ALLELE_MULTIPLICITY_MISMATCH')
        origin = assign_origin(seq, names, panel)
        marker_disrupted = False
        if origin is None:
            ambiguous += count
            if not legacy:
                read_words = {sequence_key(seq[i:i+2*FLANK+1]) for i in range(max(0, len(seq)-2*FLANK))}
                for left, right, sites in detailed:
                    l_hits = sum(sequence_key(a) in read_words for a, _, _, _ in sites)
                    r_hits = sum(sequence_key(b) in read_words for _, b, _, _ in sites)
                    disrupted = sum(sequence_key(a) not in read_words and sequence_key(b) not in read_words
                                    for a, b, _, _ in sites)
                    if disrupted > 0:
                        if r_hits == 0 and l_hits < 2 and l_hits + disrupted >= max(2, min(2, len(sites))):
                            copy_blocked[left].add('EDIT_AFFECTS_COPY_DIAGNOSTIC_MARKER')
                            marker_disrupted = True
                        if l_hits == 0 and r_hits < 2 and r_hits + disrupted >= max(2, min(2, len(sites))):
                            copy_blocked[right].add('EDIT_AFFECTS_COPY_DIAGNOSTIC_MARKER')
                            marker_disrupted = True
        else:
            confident[origin] += count
        chosen = None
        reason = None
        if origin is not None:
            if origin not in hits:
                reason = 'ASSIGNED_REFERENCE_UNALIGNED'
            else:
                reason = next((r for row in hits[origin]
                               if (r := window_exclusion(row, by_name[origin], legacy=legacy))), None)
                if reason is None:
                    chosen = origin
                    accepted[origin].extend(hits[origin])
        elif not shared_window:
            reason = 'UNRESOLVED_ORIGIN_DIFFERENT_WINDOW_CONTEXTS'
        elif set(hits) != set(names):
            reason = 'UNRESOLVED_ORIGIN_MISSING_REFERENCE_ALIGNMENT'
        else:
            signatures = {event_signature(r, by_name[k]) for k,rows in hits.items() for r in rows}
            if len(signatures) != 1:
                reason = 'UNRESOLVED_ORIGIN_DISCORDANT_WINDOW_CALLS'
            else:
                reason = next((r for name in names for row in hits[name]
                               if (r := window_exclusion(row, by_name[name], legacy=legacy))), None)
                if reason is None:
                    chosen = names[0]
                    ambiguous_accepted += count
        if chosen is None:
            unavailable += count
            if marker_disrupted and not legacy:
                combined_blocked.add('EDIT_AFFECTS_COPY_DIAGNOSTIC_MARKER')
            if exclusion_counts is not None:
                exclusion_counts[reason] = exclusion_counts.get(reason, 0) + count
        else:
            combined.extend(hits[chosen])
    n_input = reference_runs[names[0]].backend_input_reads
    population = dict(backend_input_reads=n_input, reads_after_preprocessing=sum(merged_counts.values()),
        unaligned_reads=unaligned, aligned_unassessable_reads=unavailable, copy_ambiguous_reads=ambiguous,
        copy_ambiguous_assessable_reads=ambiguous_accepted, confident_copy_reads=dict(confident))
    combined_metrics = PopulationMetrics.from_rows(combined, blocked_reasons=combined_blocked,
                                                   blocked_status='NOT_ASSESSABLE')
    copy_metrics = {n: PopulationMetrics.from_rows(accepted[n], blocked_reasons=copy_blocked[n],
                                                   blocked_status='BLOCKED') for n in names}
    return population, combined_metrics, copy_metrics
