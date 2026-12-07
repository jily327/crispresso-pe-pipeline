from peanalyzer.backend.insertion_products import insertion_products


def test_exclusive_whole_products_include_unresolved_native_rows():
    wt,pe='CATG','CAACTTG'
    def row(query,name='Reference',ref='CATG'):
        if len(query)>len(ref): ref=ref[:2]+'-'*(len(query)-len(ref))+ref[2:]
        return dict(Aligned_Sequence=query,Reference_Sequence=ref,Reference_Name=name,**{'#Reads':'2'})
    refs={'Reference':{'sequence':wt},'Prime-edited':{'sequence':pe}}
    obs=[row(wt),row(pe,'Prime-edited',pe),row('CAATT'),row('CACG'),row('AAACTTG','Prime-edited',pe),
         row('CAACTACTTG'),row('CAAATTGTG'),row('CAATG'),row('CAGCCTG'),
         row(wt,'AMBIGUOUS_Reference'),row('CANT'),row('-ATG')]
    result=insertion_products(wt,pe,refs,obs)
    assert result['aligned_reads']==sum(result['counts'].values())==24
    assert result['counts']=={'exact_WT':2,'exact_intended_insertion':2,'partial_intended_insert':2,
        'alternate_same_length_insert':2,'intended_insert_with_flank_substitutions':2,'tandem_intended_insert':2,
        'unexpected_longer_product':2,'other_observed_product':4,'unresolved_aligned':6}


def test_microhomology_junction_and_terminal_overhang_guard():
    # Multiple edit regions still decline single-insertion product categorization.
    assert insertion_products('CCG','CCAAGT',{},[]) is None
    # Junction microhomology (e.g., HiBiT-like repeat at insertion boundary) classifies
    # unambiguous full products while sending junction-ambiguous variants to unresolved_aligned.
    wt, pe = 'CCAGCTT', 'CCAGCCGTAGCTT'  # 6-bp 'CCGTAG' / 'CGTAGC' / 'GTAGCC' / 'TAGCCG' at 'AGC' microhomology
    refs = {'Reference': {'sequence': wt}, 'Prime-edited': {'sequence': pe}}
    rows = [
        dict(Aligned_Sequence=wt, Reference_Sequence=wt, Reference_Name='Reference', **{'#Reads': '5'}),
        dict(Aligned_Sequence=pe, Reference_Sequence=pe, Reference_Name='Prime-edited', **{'#Reads': '7'}),
        # Terminal query overhang + internal deletion producing accidental string match to PE must be unresolved_aligned:
        dict(Aligned_Sequence='C' + pe[:-1] + '-T', Reference_Sequence='-' + pe, Reference_Name='Prime-edited', **{'#Reads': '3'}),
        # Ambiguous junction substitution ('CCAGTCGTAGCTT' is alternate_same_length_insert at pos=2 vs flank_sub at pos=5):
        dict(Aligned_Sequence='CCAGTCGTAGCTT', Reference_Sequence='CCAG------CTT', Reference_Name='Reference', **{'#Reads': '4'}),
    ]
    res = insertion_products(wt, pe, refs, rows)
    assert res is not None and res['junction_microhomology_bp'] == 3
    assert res['counts']['exact_WT'] == 5
    assert res['counts']['exact_intended_insertion'] == 7
    assert res['counts']['unresolved_aligned'] == 7
