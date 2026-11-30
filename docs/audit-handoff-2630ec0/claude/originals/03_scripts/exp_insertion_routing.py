"""Does single-copy routing quarantine WT and PE molecules symmetrically for an
intended insertion when real prepared mates are 123 nt (150 - 9 barcode - 18 bridge)?"""
import sys
from collections import Counter
from common import rand, pair, make_target
from peanalyzer.geometry import geometry
from peanalyzer.routing import RoutingPolicy, route_pair
from peanalyzer.schemas import reverse_complement

wt = rand(200)
INS_AT, INS = 118, 'GATTACAGGT'          # 10-nt insertion just before WT position 118
pe = wt[:INS_AT] + INS + wt[INS_AT:]
spacer = wt[INS_AT - 23:INS_AT - 3]
extension = reverse_complement(pe[INS_AT - 13:INS_AT + len(INS) + 13])
target = make_target(wt, pe, spacer, extension)
report = geometry([target])
print('geometry status:', report['status'], [r['code'] for r in report['reasons']])
print('qualified mate lengths:', sorted({t['mate_length'] for t in report.get('indel_placement_qualification', {}).get('trials', [])}))
policy = RoutingPolicy()
for L in (100, 115, 118, 120, 123, 125, 128, 150):
    row = {}
    for state, mol in (('WT', wt), ('PE', pe)):
        r = route_pair(pair('x', mol, L, L), [target], report, policy)
        row[state] = r['category']
    flag = '  <-- STATE-SELECTIVE' if row['WT'] != row['PE'] else ''
    print(f'mates {L}+{L}: WT={row["WT"]:<20} PE={row["PE"]:<20}{flag}')
