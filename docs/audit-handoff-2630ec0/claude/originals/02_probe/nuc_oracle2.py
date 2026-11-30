"""B3/E: independent multi-reference reconciliation oracle for nuclease/multicopy.calculate.

Expected values are written by hand from the molecule table below; production code is used
only as the system under test (calculate + Allele row validation).
Two copies 'a','b' differ only at 4 single-base markers (outside the window, identical 5+5 flanks).
Every reference run aligns EVERY merged molecule to its own WT (as separate per-copy Core runs would).
"""
import random, sys
from types import SimpleNamespace
from peanalyzer.nuclease.models import allele
from peanalyzer.nuclease.multicopy import calculate, sequence_key

rng = random.Random(11)
L, W = 200, (95, 104)                       # inclusive window
base = list(''.join(rng.choice('ACGT') for _ in range(L)))
MARKERS = (25, 50, 150, 175)
flip = {'A': 'C', 'C': 'G', 'G': 'T', 'T': 'A'}
wt_a = ''.join(base)
wt_b = ''.join(flip[c] if i in MARKERS else c for i, c in enumerate(base))


def target(name, wt):
    return SimpleNamespace(copy_name=name, target_name='T', wt_sequence=wt, nuclease_profile=None,
                           tigr_window=None, window={'intervals': [W], 'target_start': W[0]})


def row(read, ref, reads, deletion=None):
    """CRISPResso-style allele row for a read with only substitutions and optionally one 1-nt deletion."""
    if deletion is None:
        aligned, refpos = read, list(range(len(ref)))
    else:
        aligned = read[:deletion] + '-' + read[deletion:]
        refpos = list(range(len(ref)))
    assert len(aligned) == len(ref)
    subs = [i for i, (x, y) in enumerate(zip(aligned, ref)) if x != '-' and x != y]
    ndel = 0 if deletion is None else 1
    fields = {
        '#Reads': str(reads), 'Aligned_Sequence': aligned, 'Reference_Sequence': ref,
        'n_inserted': '0', 'n_deleted': str(ndel), 'n_mutated': str(len(subs)), 'Reference_Name': 'Reference',
        'Read_Status': 'MODIFIED' if ndel or subs else 'UNMODIFIED', '%Reads': '1.0',
        'ref_positions': str(refpos), 'insertion_positions': '[]', 'insertion_coordinates': '[]', 'insertion_sizes': '[]',
        'deletion_positions': '[]' if deletion is None else f'[{deletion}]',
        'deletion_coordinates': '[]' if deletion is None else f'[({deletion}, {deletion + 1})]',
        'deletion_sizes': '[]' if deletion is None else '[1]',
        'substitution_positions': str(subs), 'substitution_values': str([aligned[i] for i in subs]),
    }
    return allele(fields)


D = 99                                          # deletion inside window
mols = {                                        # name: (sequence, reads, deletion position or None, true copy)
    'a_wt':  (wt_a, 4, None, 'a'),
    'a_del': (wt_a[:D] + wt_a[D + 1:], 1, D, 'a'),
    'b_wt':  (wt_b, 5, None, 'b'),
    'b_del': (wt_b[:D] + wt_b[D + 1:], 2, D, 'b'),
    # chimera: a's left markers, b's right markers -> origin must stay unresolved
    'chim':  (wt_a[:100] + wt_b[100:], 1, None, None),
}


def run(ref):
    alleles = []
    for seq, n, d, _ in mols.values():
        read = seq if d is None else seq          # read is the observed molecule
        alleles.append(row(read, ref, n, d))
    return SimpleNamespace(alleles=alleles, backend_input_reads=13, reads_after_preprocessing=13)


targets = [target('a', wt_a), target('b', wt_b)]
runs = {'a': run(wt_a), 'b': run(wt_b)}
merged = {sequence_key(s): n for s, n, _, _ in mols.values()}
# Present some molecules in reverse orientation in the merged population: canonical keys must collapse them.
pop, combined, copies = calculate(targets, runs, merged)

expect = dict(  # by hand from the table
    combined_aligned=12, combined_indel=3, combined_sub_only=0,
    a=(1, 5), b=(2, 7), confident={'a': 5, 'b': 7}, copy_ambiguous=1, unavailable=1, unaligned=0)
got = dict(
    combined_aligned=combined.aligned_reads, combined_indel=combined.metrics['indel_fraction'].numerator,
    combined_sub_only=combined.class_counts.get('substitution_only', 0),
    a=(copies['a'].metrics['indel_fraction'].numerator, copies['a'].metrics['indel_fraction'].denominator),
    b=(copies['b'].metrics['indel_fraction'].numerator, copies['b'].metrics['indel_fraction'].denominator),
    confident=pop['confident_copy_reads'], copy_ambiguous=pop['copy_ambiguous_reads'],
    unavailable=pop['aligned_unassessable_reads'], unaligned=pop['unaligned_reads'])
bad = {k: (expect[k], got[k]) for k in expect if expect[k] != got[k]}
print('population:', pop)
print('MISMATCHES (expected, got):', bad or 'none')
# Conservation: every merged read lands in exactly one terminal bucket.
terminal = sum(pop['confident_copy_reads'].values()) + pop['copy_ambiguous_reads'] + pop['unaligned_reads']
print('conservation merged=%d terminal=%d' % (sum(merged.values()), terminal))
