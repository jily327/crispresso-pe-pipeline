"""Scan intended-indel positions: geometry SAFE but 123+123 routing state-selective?"""
from collections import Counter
from common import rand, pair, make_target
from peanalyzer.geometry import geometry
from peanalyzer.routing import RoutingPolicy, route_pair
from peanalyzer.schemas import reverse_complement

policy = RoutingPolicy()
MATE = 123
tally = Counter()
examples = []
for kind, size in (('ins', 3), ('ins', 10), ('del', 3), ('del', 10)):
    for trial in range(3):
        wt = rand(200)
        for site in range(95, 140, 1):
            if kind == 'ins':
                pe = wt[:site] + rand(size) + wt[site:]
            else:
                pe = wt[:site] + wt[site + size:]
            spacer = wt[site - 30:site - 10]
            ext = reverse_complement(pe[site - 20:site + 8])
            t = make_target(wt, pe, spacer, ext)
            try:
                rep = geometry([t])
            except Exception as e:
                tally[kind, size, 'geometry_error'] += 1
                continue
            if rep['status'] == 'BLOCKED':
                tally[kind, size, 'blocked'] += 1
                continue
            cats = {s: route_pair(pair('x', m, MATE, MATE), [t], rep, policy)['category'] for s, m in (('WT', wt), ('PE', pe))}
            key = 'selective' if cats['WT'] != cats['PE'] else 'both_assigned' if cats['WT'] == 'ASSIGNED_COPY' else 'both_quarantined'
            tally[kind, size, key] += 1
            if key == 'selective' and len(examples) < 6:
                examples.append((kind, size, site, cats))
for k in sorted(tally):
    print(k, tally[k])
for e in examples:
    print('example', e)
