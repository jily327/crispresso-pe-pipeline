"""Matched-reference controls for copy-conditioned measurements at observed mate lengths."""
from collections import Counter

from peanalyzer.fastq import FastqRecord
from peanalyzer.observability import physical_forward_mate
from peanalyzer.schemas import reverse_complement

SELECTIVE = 'EDIT_STATE_SELECTIVE_COPY_ROUTING'
CROSS_COPY = 'CROSS_COPY_ROUTING_IN_MATCHED_GEOMETRY'
CONTRACT_V1 = 'matched-amplicon-ends-at-observed-physical-mate-lengths-v1'
CONTRACT_V2 = 'matched-amplicon-ends-at-observed-lengths-and-phred-masks-v2'


def observed_pair_geometry(pair, targets):
    return (len(pair[0].sequence), len(pair[1].sequence), physical_forward_mate(pair, targets) or 0)


def _quality_mask(record, min_quality):
    threshold = 33 + min_quality
    return ''.join('I' if q >= threshold else ':' for q in record.quality_line.rstrip(b'\r\n'))


def observed_pair_quality_profile(pair, targets, min_quality=30):
    return (_quality_mask(pair[0], min_quality),
            _quality_mask(pair[1], min_quality),
            physical_forward_mate(pair, targets) or 0)


def _states(target, geometry):
    states = {'WT':target.wt_sequence, 'PE':target.prime_edited_sequence}
    source = geometry['copies'][target.copy_name].get('native_reference', {}).get('extension_match', {})
    if source.get('status') == 'copy_polymorphism':
        converted = list(target.prime_edited_sequence)
        for site in source['mismatches']:
            converted[site['original_pe_position']] = site['expected']
        states['PE_SNP_converted'] = ''.join(converted)
    return states


def matched_pair(sequence, lengths, forward, quality_masks=None):
    # A simulated control contains the biological reference up to the measured
    # mate length. Bases beyond a molecular end cannot supply copy evidence.
    reads = [sequence[:n] if mate == forward else reverse_complement(sequence[-n:])
             for mate, n in enumerate(lengths, 1)]
    quals = []
    for m, seq in enumerate(reads, 1):
        if quality_masks is None:
            q = 'I' * len(seq)
        else:
            mask = quality_masks[m - 1]
            q = mask[:len(seq)] + 'I' * max(0, len(seq) - len(mask))
        quals.append(q)
    return tuple(FastqRecord(f'@matched/{m}\n'.encode(), (seq + '\n').encode(), b'+\n', (q + '\n').encode())
                 for m, (seq, q) in enumerate(zip(reads, quals), 1))


def copy_routing_eligibility(geometries: Counter, targets, geometry, policy, *, legacy=False,
                             quality_profiles: Counter | None = None):
    """Apply the actual router to WT and PE controls matched to each observed geometry and Phred mask.

    A failure invalidates the producing copy and any recipient of a cross-route.
    Physical assignments, including true zeros in the routing ledger, remain QC.
    """
    from peanalyzer.routing import route_pair
    reasons = {t.copy_name:set() for t in targets}
    trials = []
    profiles_by_geom = {}
    if quality_profiles is not None:
        for (q1, q2, obs_fwd), qcount in quality_profiles.items():
            profiles_by_geom.setdefault((len(q1), len(q2), obs_fwd), Counter())[q1, q2] += qcount
    for (r1, r2, observed_forward), count in sorted(geometries.items()):
        for forward in ((observed_forward,) if observed_forward else (1, 2)):
            critical = {1: set(), 2: set()}
            for t in sorted(targets,key=lambda t:t.copy_name):
                outcomes = {}
                for state, seq in _states(t, geometry).items():
                    pair = matched_pair(seq, (r1,r2), forward)
                    row = route_pair(pair,targets,geometry,policy,legacy=legacy)
                    outcomes[state] = dict(assigned_copy=row['assigned_copy'],category=row['category'])
                    mate_lens = {1: len(pair[0].sequence), 2: len(pair[1].sequence)}
                    actual_fwd = 1 if legacy else forward
                    for ev in row.get('evidence', ()):
                        for obs in ev.get('observations', ()):
                            m, qp = obs['mate'], obs['query_position']
                            raw_idx = qp if m == actual_fwd else (mate_lens[m] - 1 - qp)
                            if 0 <= raw_idx < (r1 if m == 1 else r2):
                                critical[m].add(raw_idx)
                calls = {outcome['assigned_copy'] for outcome in outcomes.values()}
                if len(calls) > 1:
                    reasons[t.copy_name].add(SELECTIVE)
                for recipient in calls - {None,t.copy_name}:
                    reasons[t.copy_name].add(CROSS_COPY)
                    reasons[recipient].add(CROSS_COPY)
                trials.append(dict(source_copy=t.copy_name, r1_length=r1, r2_length=r2,
                                   observed_forward_mate=observed_forward or None, control_forward_mate=forward,
                                   observed_pairs=count, states=outcomes))
            geom_profiles = profiles_by_geom.get((r1, r2, observed_forward))
            if geom_profiles and (critical[1] or critical[2]):
                c1, c2 = sorted(critical[1]), sorted(critical[2])
                all_high = (tuple('I' for _ in c1), tuple('I' for _ in c2))
                grouped = Counter()
                for (q1, q2), qcount in geom_profiles.items():
                    sig = (tuple(q1[i] for i in c1), tuple(q2[i] for i in c2))
                    if sig != all_high:
                        grouped[sig] += qcount
                for (sig1, sig2), qcount in sorted(grouped.items()):
                    m1 = ['I'] * r1
                    m2 = ['I'] * r2
                    for idx, ch in zip(c1, sig1):
                        m1[idx] = ch
                    for idx, ch in zip(c2, sig2):
                        m2[idx] = ch
                    masks = (''.join(m1), ''.join(m2))
                    q_spec = dict(r1_low_q_diagnostic_positions=[i for i, ch in zip(c1, sig1) if ch != 'I'],
                                  r2_low_q_diagnostic_positions=[i for i, ch in zip(c2, sig2) if ch != 'I'])
                    for t in sorted(targets, key=lambda t: t.copy_name):
                        outcomes = {}
                        for state, seq in _states(t, geometry).items():
                            pair = matched_pair(seq, (r1, r2), forward, quality_masks=masks)
                            row = route_pair(pair, targets, geometry, policy, legacy=legacy)
                            outcomes[state] = dict(assigned_copy=row['assigned_copy'], category=row['category'])
                        calls = {outcome['assigned_copy'] for outcome in outcomes.values()}
                        if len(calls) > 1:
                            reasons[t.copy_name].add(SELECTIVE)
                        for recipient in calls - {None, t.copy_name}:
                            reasons[t.copy_name].add(CROSS_COPY)
                            reasons[recipient].add(CROSS_COPY)
                        trials.append(dict(source_copy=t.copy_name, r1_length=r1, r2_length=r2,
                                           observed_forward_mate=observed_forward or None, control_forward_mate=forward,
                                           observed_pairs=qcount, quality_profile=q_spec, states=outcomes))
    for copy in reasons:
        controls = [t for t in trials if t['source_copy'] == copy]
        if controls and not any(all(s['assigned_copy'] == copy for s in t['states'].values()) for t in controls):
            if not reasons[copy]:
                reasons[copy].add('NO_MATCHED_STATE_ROUTING_SUPPORT')
    return dict(contract=CONTRACT_V1 if quality_profiles is None else CONTRACT_V2,
                observed_pairs=sum(geometries.values()),trials=trials,
                reason_codes={copy:sorted(values) for copy,values in sorted(reasons.items())})
