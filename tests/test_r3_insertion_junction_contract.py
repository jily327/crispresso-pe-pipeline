"""R3-06: documented contract for insertions whose boundary is not unique.

Before 2a60f8c, ``insertion_products`` returned ``None`` whenever the insertion
boundary was not unique (homopolymer or junction microhomology), so no
supplementary insertion categories were reported. From 2a60f8c the edit is
categorised and the ambiguity is recorded:

* ``candidate_boundaries`` lists every WT boundary that reproduces the edit and
  ``junction_microhomology_bp = len(candidate_boundaries) - 1``;
* exact WT and exact intended product identities are boundary-independent;
* any other full allele receives a category only if every candidate boundary
  yields the same category, otherwise it is ``unresolved_aligned``;
* multiple edit regions (no single insertion reproduces the edit) still decline.

These are supplementary allele interpretations; they never change native counts
(their failure is isolated: ``test_r3_native_isolation``).
"""
from peanalyzer.backend.insertion_products import CLASSES, insertion_products


def rows(*items):
    return [dict(Aligned_Sequence=seq, Reference_Sequence=ref, Reference_Name=name, **{'#Reads': str(n)})
            for seq, ref, name, n in items]


def test_homopolymer_insertion_is_categorised_with_recorded_ambiguity():
    empty = insertion_products('AAA', 'AAAA', {}, [])
    assert empty is not None  # previously None
    assert empty['candidate_boundaries'] == [0, 1, 2, 3] and empty['junction_microhomology_bp'] == 3
    assert empty['boundary'] == 0 and empty['inserted_length'] == 1
    assert empty['counts'] == {k: 0 for k in CLASSES} and empty['aligned_reads'] == 0


def test_boundary_independent_identities_and_disagreeing_boundaries():
    wt, pe = 'GCAAATG', 'GCAAAATG'
    refs = {'Reference': {'sequence': wt}, 'Prime-edited': {'sequence': pe}}
    result = insertion_products(wt, pe, refs, rows(
        (wt, wt, 'Reference', 5),
        (pe, pe, 'Prime-edited', 7),
        # Tandem insert: the same category at every candidate boundary.
        ('GCAAAAATG', 'GCAAA-ATG', 'Prime-edited', 2),
        # Same length, one changed base: 'alternate' at boundary 4, 'flank substitution' elsewhere.
        ('GCAACATG', pe, 'Prime-edited', 3),
        # A terminal reference gap is never a full allele.
        ('TGCAAAATG', '-' + pe, 'Prime-edited', 4),
    ))
    assert result['candidate_boundaries'] == [2, 3, 4, 5] and result['junction_microhomology_bp'] == 3
    counts = result['counts']
    assert counts['exact_WT'] == 5 and counts['exact_intended_insertion'] == 7
    assert counts['tandem_intended_insert'] == 2
    assert counts['alternate_same_length_insert'] == counts['intended_insert_with_flank_substitutions'] == 0
    assert counts['unresolved_aligned'] == 3 + 4
    assert sum(counts.values()) == result['aligned_reads'] == 21


def test_unique_boundary_is_unchanged_and_multiple_regions_decline():
    unique = insertion_products('CCGTT', 'CCGAATT', {}, [])
    assert unique['boundary'] == 3 and 'candidate_boundaries' not in unique
    assert insertion_products('CCG', 'CCAAGT', {}, []) is None
    assert insertion_products('AAAA', 'AAA', {}, []) is None  # deletions are out of scope
