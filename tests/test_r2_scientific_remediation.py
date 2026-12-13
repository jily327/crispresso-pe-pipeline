"""Round 2 scientific & software audit regression suite (Gemini NEW-01..09 & Claude N-01..05)."""
from collections import Counter
import csv
import gzip
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

from openpyxl import load_workbook
import pytest
import yaml

import m5_fixtures
from peanalyzer.analysis_fastq import prepare_analysis_fastqs
from peanalyzer.backend.core import verify_routing_output
from peanalyzer.backend.insertion_products import insertion_products
from peanalyzer.backend.native_runs import reproduction_command
from peanalyzer.demux import demultiplex
from peanalyzer.demux_verify import VerifiedSample, sha256_file
from peanalyzer.gui.artifacts import sources
from peanalyzer.gui.measurement_catalog import project_catalog
from peanalyzer.gui.models import Source
from peanalyzer.gui.scientific_projection import multicopy_nuclease_panels, site_panels
from peanalyzer.gui.scientific_workbook import scientific_sheets
from peanalyzer.gui.summary_workbook import FILENAME, verify_summary, write_summary
from peanalyzer.haplotypes import build_panel, measure_sample
from peanalyzer.measurement_exports import DERIVED, NATIVE, QC, make_document, verify_measurement_exports, write_measurement_exports
from peanalyzer.metrics.production import RUNTIME_DIGEST, collect_metrics, digest
from peanalyzer.metrics.products import aligned_products, prepared_products
from peanalyzer.nuclease.models import Allele, MulticopyNucleaseResult, NucleaseMetricResult, allele
from peanalyzer.nuclease.multicopy import calculate as calculate_multicopy, sequence_key, window_exclusion
from peanalyzer.nuclease.targets import NucleaseTarget
from peanalyzer.remediation import panel as pe_panel
from peanalyzer.reporting import build_report_spec, render_html
from peanalyzer.routing import route_analysis
from peanalyzer.routing_eligibility import CONTRACT_V2, SELECTIVE
from peanalyzer.schemas import Config, Target, reverse_complement
from peanalyzer.site_exports import verify_site_exports, write_site_exports
from peanalyzer.site_statistics import ARTIFACT as SITE_ARTIFACT, site_observations
from peanalyzer.statistical_models import StatisticsResult
from peanalyzer.statistics import calculate_contrasts, load_contrasts, stats


def _write_barcoded_pool(root, pairs_spec):
    """Write F1/RB ('1B') barcoded raw FASTQ files with explicit sequence and Phred strings."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    f_prefix = 'GCTTGCGTTGGAGTGAGTACGGTGTGC'
    r_prefix = 'CTGTGTAGTGAGTTGGATGCTGGATGG'
    for mate, prefix in ((1, f_prefix), (2, r_prefix)):
        with gzip.open(root / f'R{mate}.fq.gz', 'wt') as handle:
            for idx, (r1_seq, r1_qual, r2_seq, r2_qual) in enumerate(pairs_spec):
                body = r1_seq if mate == 1 else r2_seq
                qual = r1_qual if mate == 1 else r2_qual
                full_seq = prefix + body
                full_qual = ('I' * len(prefix)) + qual
                handle.write(f'@pair-{idx}/{mate}\n{full_seq}\n+\n{full_qual}\n')
    (root / 'samples.csv').write_text(
        'sample_name,barcode_id,forward_barcode_id,reverse_barcode_id\nS1,1B,F1,RB\n'
    )
    demultiplex(r1=root / 'R1.fq.gz', r2=root / 'R2.fq.gz',
                samples_path=root / 'samples.csv', config=Config(schema_version=1),
                output=root / 'demux')
    prepare_analysis_fastqs(root / 'demux', root / 'prepared')
    return root / 'prepared'


def test_new01_positional_phred_quality_routing_gate(tmp_path):
    """Gemini NEW-01 (ADV-01): 3' Phred decay (<Q30) on shifted insertion diagnostic SNP blocks copy cohort."""
    base_wt = (
        'GACACTCGCTATGAATCTCTGATTTACCCACTCTGCCAAACTCCAGCGCGGTCAGTTCCATCACCCTAAG'
        'TAACCGAATAATGCGTTCGCTCTATTGACTACGACGCGCTCATTCCCTTGTCGGAGAGTTATGGAACAAG'
        'GACGCTGTCTGAGACTAGAAGACAGATAGTGCACACGACCGGCGTCGGAGAAACTCTATT'
    )
    assert len(base_wt) == 200
    # base_wt[79] == 'A', base_wt[80] == 'A' -> start and end insertion with 'C'/'G' for unique edit placement
    ins = 'CGTCGCTTCCGACTAGGCTATTCGG'  # 25-bp insertion at pos 80 shifts downstream SNP 108 -> 133
    def make_copy(name, wt_seq):
        pe_seq = wt_seq[:80] + ins + wt_seq[80:]
        return pe_panel()[0].model_copy(update=dict(
            target_name='T1', copy_name=name, wt_sequence=wt_seq, prime_edited_sequence=pe_seq,
            pegRNA_spacer=wt_seq[50:70], pegRNA_extension=reverse_complement(pe_seq[60:115]),
            nicking_guide=None, pegRNA_scaffold=None, quantification_window_coordinates=None,
        ))
    wt2 = list(base_wt)
    for p in (20, 108):
        wt2[p] = 'A' if wt2[p] != 'A' else 'C'
    t1, t2 = make_copy('copy1', base_wt), make_copy('copy2', ''.join(wt2))

    # 50 WT + 50 PE from copy1; R1=148 nt ([0..120) Q35 'D', [120..148) Q25 ':'), R2=90 nt (Q35 'D').
    q_r1 = ('D' * 120) + (':' * 28)
    q_r2 = 'D' * 90
    pairs = []
    for seq in [t1.wt_sequence] * 50 + [t1.prime_edited_sequence] * 50:
        pairs.append((seq[:148], q_r1, reverse_complement(seq[-90:]), q_r2))
    prepared = _write_barcoded_pool(tmp_path, pairs)
    routing_dir = tmp_path / 'routing'
    manifest = route_analysis(prepared, '1B', [t1, t2], routing_dir)
    assert manifest['copy_routing_eligibility']['contract'] == CONTRACT_V2
    assert SELECTIVE in manifest['copy_routing_eligibility']['reason_codes']['copy1']
    verified = verify_routing_output(routing_dir)
    assert SELECTIVE in verified['copy_routing_eligibility']['reason_codes']['copy1']

    m4 = collect_metrics(analysis_root=prepared, sample_id='1B', targets=[t1, t2], analysis_id='adv01',
                         comparator_root=tmp_path / 'comparator', routing_root=routing_dir,
                         runtime_digest=RUNTIME_DIGEST)
    assert m4.target_metrics.total_precise_pe.status == 'REPORTABLE'
    assert (m4.target_metrics.total_precise_pe.numerator, m4.target_metrics.total_precise_pe.denominator) == (50, 100)
    assert m4.copies['copy1'].precise.status == 'BLOCKED'
    assert m4.copies['copy1'].precise.numerator is None
    assert SELECTIVE in m4.copies['copy1'].precise.reason_codes


def _mock_nuclease_allele(seq, ref, reads):
    """Construct a valid authoritative CRISPResso Allele object for aligned sequence vs WT ref."""
    assert len(seq) <= len(ref)
    if seq == ref:
        return allele({
            '#Reads': str(reads), '%Reads': '50.0', 'Reference_Name': 'Reference', 'Read_Status': 'UNMODIFIED',
            'Aligned_Sequence': seq, 'Reference_Sequence': ref,
            'n_inserted': '0', 'n_deleted': '0', 'n_mutated': '0',
            'ref_positions': str(list(range(len(ref)))),
            'insertion_positions': '[]', 'insertion_coordinates': '[]', 'insertion_sizes': '[]',
            'deletion_positions': '[]', 'deletion_coordinates': '[]', 'deletion_sizes': '[]',
            'substitution_positions': '[]', 'substitution_values': '[]',
        })
    # Support simple internal deletion + substitutions relative to ref (window 105-114)
    del_len = len(ref) - len(seq)
    if del_len > 0:
        # Deletion starting at 113..113+del_len-1
        d_start, d_end = 113, 113 + del_len
        aligned = seq[:d_start] + ('-' * del_len) + seq[d_start:]
    else:
        aligned = seq
        d_start = d_end = 0
    win = set(range(105, 115))
    del_in_win = [p for p in range(d_start, d_end) if p in win]
    del_coords = [(del_in_win[0], del_in_win[-1] + 1)] if del_in_win else []
    del_sizes = [len(del_in_win)] if del_in_win else []
    subs = [i for i in range(len(ref)) if aligned[i] != '-' and aligned[i] != ref[i] and i in win]
    sub_vals = [aligned[i] for i in subs]
    n_del = len(del_in_win)
    n_mut = len(subs)
    return allele({
        '#Reads': str(reads), '%Reads': '25.0', 'Reference_Name': 'Reference',
        'Read_Status': 'MODIFIED' if (n_del or n_mut) else 'UNMODIFIED',
        'Aligned_Sequence': aligned, 'Reference_Sequence': ref,
        'n_inserted': '0', 'n_deleted': str(n_del), 'n_mutated': str(n_mut),
        'ref_positions': str(list(range(len(ref)))),
        'insertion_positions': '[]', 'insertion_coordinates': '[]', 'insertion_sizes': '[]',
        'deletion_positions': str(del_in_win), 'deletion_coordinates': str(del_coords), 'deletion_sizes': str(del_sizes),
        'substitution_positions': str(subs), 'substitution_values': repr(sub_vals),
    })


def test_new02_multicopy_nuclease_marker_disruption_and_unilateral_flanking():
    """Gemini NEW-02 (ADV-02 Variants A & B + unilateral markers): block marker-depleted copy/combined."""
    from m8_fixtures import WT, substitute

    # Variant A (shared_window=True): markers at 25 (upstream) and 122 (downstream, 8 bp outside 105-114).
    wt_a = WT
    wt_b = substitute(substitute(WT, 25), 122)
    t_a = NucleaseTarget(analysis_mode='indel_nuclease', target_name='T1', copy_name='copy_a',
                         wt_sequence=wt_a, quantification_window_coordinates='105-114')
    t_b = NucleaseTarget(analysis_mode='indel_nuclease', target_name='T1', copy_name='copy_b',
                         wt_sequence=wt_b, quantification_window_coordinates='105-114')
    del_a = wt_a[:113] + wt_a[128:]  # 15-bp deletion 113..127 erases marker 122 while touching window 113..114
    molecules = [(wt_a, 50), (del_a, 50), (wt_b, 50)]
    merged = {sequence_key(s): n for s, n in molecules}
    runs = {
        'copy_a': SimpleNamespace(backend_input_reads=150, alleles=[_mock_nuclease_allele(s, wt_a, n) for s, n in molecules]),
        'copy_b': SimpleNamespace(backend_input_reads=150, alleles=[_mock_nuclease_allele(s, wt_b, n) for s, n in molecules]),
    }
    pop, comb, copies = calculate_multicopy([t_a, t_b], runs, merged, exclusion_counts={})
    assert comb.status == 'REPORTABLE'
    assert (comb.metrics['indel_fraction'].numerator, comb.metrics['indel_fraction'].denominator) == (50, 150)
    assert copies['copy_a'].status == 'BLOCKED'
    assert 'EDIT_AFFECTS_COPY_DIAGNOSTIC_MARKER' in copies['copy_a'].reason_codes
    assert copies['copy_b'].status == 'REPORTABLE'
    assert (copies['copy_b'].metrics['indel_fraction'].numerator, copies['copy_b'].metrics['indel_fraction'].denominator) == (0, 50)

    # GUI projection withholds blocked copy_a ratios as None (never 0/50 = 0.0%!)
    src = Source(artifact_id='r', name='result.json', sha256='0' * 64, size_bytes='1', kind='json', downloadable=True)
    panels = multicopy_nuclease_panels(SimpleNamespace(
        sample_id='S1', target_id='T1', status=comb.status, population=pop,
        windows={'copy_a': t_a.window, 'copy_b': t_b.window}, combined=comb, copies=copies,
    ), src)
    copy_a_panel = next(p for p in panels if p.population == 'Copy · copy_a' and p.method.startswith('Nuclease outcomes'))
    assert copy_a_panel.status == 'BLOCKED'
    assert all(m.fraction is None and m.numerator is None for m in copy_a_panel.measurements)

    # Variant B (shared_window=False): markers at 25, 118 (inside local +-5 context of 105-114 -> not shared_window), 126.
    wt_b2 = substitute(substitute(substitute(WT, 25), 118), 126)
    t_b2 = NucleaseTarget(analysis_mode='indel_nuclease', target_name='T1', copy_name='copy_b',
                          wt_sequence=wt_b2, quantification_window_coordinates='105-114')
    runs2 = {
        'copy_a': SimpleNamespace(backend_input_reads=150, alleles=[_mock_nuclease_allele(s, wt_a, n) for s, n in molecules]),
        'copy_b': SimpleNamespace(backend_input_reads=150, alleles=[_mock_nuclease_allele(s, wt_b2, n) for s, n in molecules]),
    }
    _, comb2, copies2 = calculate_multicopy([t_a, t_b2], runs2, merged, exclusion_counts={})
    assert copies2['copy_a'].status == 'BLOCKED'
    assert comb2.status == 'NOT_ASSESSABLE'
    assert 'EDIT_AFFECTS_COPY_DIAGNOSTIC_MARKER' in comb2.reason_codes

    # Unilateral marker panel (markers only upstream at 25 and 50; zero downstream markers):
    wt_b_uni = substitute(substitute(WT, 25), 50)
    t_b_uni = NucleaseTarget(analysis_mode='indel_nuclease', target_name='T1', copy_name='copy_b',
                             wt_sequence=wt_b_uni, quantification_window_coordinates='105-114')
    _, comb_uni, copies_uni = calculate_multicopy(
        [t_a, t_b_uni],
        {'copy_a': SimpleNamespace(backend_input_reads=100, alleles=[_mock_nuclease_allele(wt_a, wt_a, 50), _mock_nuclease_allele(wt_b_uni, wt_a, 50)]),
         'copy_b': SimpleNamespace(backend_input_reads=100, alleles=[_mock_nuclease_allele(wt_a, wt_b_uni, 50), _mock_nuclease_allele(wt_b_uni, wt_b_uni, 50)])},
        {sequence_key(wt_a): 50, sequence_key(wt_b_uni): 50}, exclusion_counts={},
    )
    assert comb_uni.status == 'REPORTABLE'
    assert copies_uni['copy_a'].status == copies_uni['copy_b'].status == 'BLOCKED'
    assert copies_uni['copy_a'].reason_codes == ['EDIT_NOT_FLANKED_BY_COPY_DIAGNOSTICS']


def test_new03_two_site_extension_marker_q30_and_m4_eligibility_propagation(tmp_path):
    """Gemini NEW-03 (G-01 extension marker, ADV-03A 1-SNP Q5 leak, ADV-03B selective observability leak)."""
    from peanalyzer.workflow_sites import _excluded_marker_positions

    # 1. G-01: 2-copy 2-site panel with flanking SNPs at 20 & 210 PLUS RTT extension polymorphism at 156.
    wt1 = list(pe_panel()[0].wt_sequence)
    assert len(wt1) == 240
    wt2 = list(wt1)
    for p in (20, 156, 210):
        wt2[p] = 'A' if wt2[p] != 'A' else 'C'
    def two_site(copy_name, wt_chars):
        wt_s = ''.join(wt_chars)
        pe_chars = list(wt_chars)
        for p in (110, 120):
            pe_chars[p] = 'G' if pe_chars[p] != 'G' else 'T'
        pe_s = ''.join(pe_chars)
        return Target(
            target_name='T1', copy_name=copy_name, wt_sequence=wt_s, prime_edited_sequence=pe_s,
            pegRNA_spacer=wt_s[90:110],
            # Extension derived from copy1 spanning 100..165 -> covers pos 156!
            pegRNA_extension=reverse_complement((''.join(wt1)[:110] + pe_s[110:121] + ''.join(wt1)[121:])[100:165]),
        )
    c1, c2 = two_site('copy1', wt1), two_site('copy2', wt2)
    excluded = _excluded_marker_positions([c1, c2])
    assert 156 in excluded['copy2']
    copies = {t.copy_name: {'WT': t.wt_sequence, 'PE': t.prime_edited_sequence} for t in (c1, c2)}
    built = build_panel('T1', copies, excluded_positions=excluded)
    assert all(not (s <= 156 < s + 15) for s in built.marker_starts)

    # Simulate 50 copy2 WT + 50 copy2 RTT-converted AB (pos 156 converted to copy1's base!)
    rtt_ab = list(c2.prime_edited_sequence)
    rtt_ab[156] = c1.wt_sequence[156]
    rtt_ab = ''.join(rtt_ab)
    r1_p, r2_p = tmp_path / 'g01_R1.fq.gz', tmp_path / 'g01_R2.fq.gz'
    with gzip.open(r1_p, 'wt') as f1, gzip.open(r2_p, 'wt') as f2:
        for i, mol in enumerate([c2.wt_sequence] * 50 + [rtt_ab] * 50):
            f1.write(f'@m{i}/1\n{mol}\n+\n{"I"*len(mol)}\n')
            f2.write(f'@m{i}/2\n{reverse_complement(mol)}\n+\n{"I"*len(mol)}\n')
    sample = VerifiedSample('S1', 100, r1_p, r2_p, sha256_file(r1_p), sha256_file(r2_p))
    measured = measure_sample(sample, built, (0, 0), False)
    assert measured['two_site_q30']['copies']['copy2']['double_edit'] == {'numerator': 50, 'denominator': 100, 'fraction': 0.5}

    # 2. ADV-03A & ADV-03B: M4 copy-block and selective-observability propagation across site_observations & site_panels
    m4_raw = m5_fixtures.result_document('bc001', 'T1', 5, 10)
    m4_raw['eligibility']['routing_geometry_status'] = 'BLOCKED'
    for copy_key in ('copy1', 'copy2'):
        for kind in ('native', 'precise'):
            m4_raw['copies'][copy_key][kind].update(
                status='BLOCKED', numerator=None, denominator=None,
                reason_codes=['INSUFFICIENT_PAIR_DIAGNOSTICS_FOR_ROUTING_POLICY'],
            )
        m4_raw['copies'][copy_key]['copy_metric_status'] = 'BLOCKED'
    m4_raw['target_metrics']['total_precise_pe'].update(
        status='NOT_ASSESSABLE', numerator=None, denominator=None,
        reason_codes=['STATE_DEPENDENT_PRODUCT_OBSERVABILITY'],
    )
    m4_raw['eligibility']['target_metric_status'] = 'NOT_ASSESSABLE'
    m4_raw['eligibility']['block_reason_codes'] = [
        'INSUFFICIENT_PAIR_DIAGNOSTICS_FOR_ROUTING_POLICY',
        'STATE_DEPENDENT_PRODUCT_OBSERVABILITY',
    ]
    targets_m4 = m4_raw['product_evidence']['target']['targets']
    for item in targets_m4:
        pe_l = list(item['prime_edited_sequence'])
        pos0 = next(i for i, (a, b) in enumerate(zip(item['wt_sequence'], pe_l)) if a != b)
        pe_l[pos0 + 3] = 'A' if item['wt_sequence'][pos0 + 3] != 'A' else 'C'
        item['prime_edited_sequence'] = ''.join(pe_l)
    m4_raw['provenance']['target_definitions_sha256'] = digest(targets_m4)

    from peanalyzer.canonical_site_metric import CONTRACT as CANON_CONTRACT, canonical_site_metric, copy_site_eligibility
    from peanalyzer.haplotypes import counts_report
    from peanalyzer.metrics import MetricResult
    from peanalyzer.schemas import Sample
    grp = dict(
        combined=counts_report(Counter(WT=5, AB=5)),
        copies={'copy1': counts_report(Counter(WT=5)), 'copy2': counts_report(Counter(AB=5))},
        unresolved_copy=counts_report(Counter()),
    )
    refs_d = {t['copy_name']: {'WT': t['wt_sequence'], 'PE': t['prime_edited_sequence']} for t in targets_m4}
    coords_d = {c: [i for i, (a, b) in enumerate(zip(v['WT'], v['PE'])) if a != b] for c, v in refs_d.items()}
    m4_obj = MetricResult.model_validate(m4_raw)
    site_doc = dict(
        contract='intended-sites-v1.1', sample_id='bc001', target_name='T1', input_pairs=10,
        prepared_manifest_sha256=m4_obj.provenance.prepared_manifest_sha256,
        status='ASSESSED', two_site_q30=grp, full_templates=grp,
        reference_panel_sha256=digest(refs_d), site_coordinates_0based=coords_d,
        copy_marker_starts_0based=[], site_min_phred=30, copy_marker_length=15, site_flank_length=12,
        analysis_trim_5p=[0, 0],
        canonical_eligibility_contract=CANON_CONTRACT,
        exact_double_edit_fraction=canonical_site_metric(m4_obj.target_metrics.total_precise_pe),
        copy_eligibility=copy_site_eligibility(m4_obj),
    )
    cell = tmp_path / 'cell'
    cell.mkdir()
    site_path = cell / SITE_ARTIFACT
    site_path.write_text(json.dumps(site_doc))
    write_site_exports(cell, site_doc)
    verify_site_exports(cell, site_doc)
    m4_raw['provenance']['artifacts'][SITE_ARTIFACT] = dict(sha256=sha256_file(site_path), size_bytes=site_path.stat().st_size)
    m4_obj = MetricResult.model_validate(m4_raw)
    res_path = cell / 'result.json'
    res_path.write_text(json.dumps(m4_raw))
    obs = site_observations(
        m4_obj,
        Sample(sample_name='bio1', barcode_id='bc001', forward_barcode_id='F1', reverse_barcode_id='RB',
               editor='PE', treatment='A', dpi=6, biological_replicate='1', paired=False),
        res_path, tmp_path, {}, {},
    )
    by_key = {(o.metric_name, o.copy_name): o for o in obs}
    # Copy series in both two_site_q30 and full_templates are BLOCKED (ADV-03A fixed):
    for m_name in ('intended_sites.two_site_q30.double_edit', 'intended_sites.full_templates.double_edit'):
        for cp in ('copy1', 'copy2'):
            assert by_key[m_name, cp].status == 'BLOCKED'
            assert by_key[m_name, cp].fraction is None
    # Combined full_templates is NOT_ASSESSABLE due to STATE_DEPENDENT_PRODUCT_OBSERVABILITY (ADV-03B / SCI-05 fixed):
    assert by_key['intended_sites.full_templates.double_edit', None].status == 'NOT_ASSESSABLE'
    assert by_key['intended_sites.full_templates.double_edit', None].fraction is None
    assert by_key['intended_sites.full_templates.double_edit', None].reason_codes == ['STATE_DEPENDENT_PRODUCT_OBSERVABILITY']
    # Combined two_site_q30 (local 25-bp Q30 site calls, independent of whole-product length!) stays REPORTABLE:
    assert by_key['intended_sites.two_site_q30.double_edit', None].status == 'REPORTABLE'
    assert by_key['intended_sites.two_site_q30.double_edit', None].fraction == 0.5


def test_new04_and_claude_n01_native_eligibility_consistency(tmp_path):
    """Gemini NEW-04 & Claude N-01: blocked M4 target_crispresso_native_pe withholds native fraction everywhere."""
    result = SimpleNamespace(
        sample_id='bc001', target_id='T1',
        target_metrics=SimpleNamespace(
            target_crispresso_native_pe=SimpleNamespace(
                metric_name='target_crispresso_native_pe', numerator=None, denominator=None,
                status='BLOCKED', reason_codes=['DIAGNOSTIC_IN_AUTHORITATIVE_QUANTIFICATION_WINDOW'],
                population_scope='target_all_prepared', copy_id=None,
            ),
            total_precise_pe=SimpleNamespace(
                metric_name='total_precise_pe', numerator=30, denominator=100,
                status='REPORTABLE', reason_codes=[], population_scope='target_all_prepared', copy_id=None,
                products=SimpleNamespace(exact_wt=70, exact_pe=30, denominator_exclusions=5, unresolved_unassessable=5),
            ),
        ),
        derived_metrics={}, copies={}, anchor_evidence={},
    )
    (tmp_path / 'result.json').write_text('{}')
    run = dict(
        id='comparator/copy1', mode='native_prime_editing', population='all_prepared_pairs', copy='copy1',
        paths={}, sha256={}, execution_status='COMPLETED', extraction_status='PASS', recount_status='PASS',
        direct_parity_status='NOT_RUN', runtime_identity_status='VERIFIED', reasons=[],
        counts={'backend_input_reads': 105, 'aligned_reads': 105, 'numerator': 30, 'denominator': 105},
        per_reference={'Prime-edited': {'Reads_aligned': 30, 'Modified': 0}},
    )
    (tmp_path / 'native_runs.json').write_text(json.dumps(dict(sample_id='bc001', target_name='T1', runs=[run])))
    write_measurement_exports(tmp_path, result)
    verify_measurement_exports(tmp_path, result)
    doc = make_document(tmp_path, result)
    native_frac = next(r for r in doc['rows'] if r['measurement_source'] == NATIVE and r['measurement'] == 'Prime-edited reference fraction')
    assert (native_frac['numerator'], native_frac['denominator'], native_frac['fraction']) == (None, None, None)
    assert native_frac['eligibility'] == 'BLOCKED'
    assert native_frac['reasons'] == ['DIAGNOSTIC_IN_AUTHORITATIVE_QUANTIFICATION_WINDOW']
    assert '30 / 105' in native_frac['observation']

    recs = {f'metrics/bc001/T1/{p.name}': SimpleNamespace(sha256=sha256_file(p), size_bytes=p.stat().st_size) for p in tmp_path.iterdir()}
    rows, _ = project_catalog('metrics/bc001/T1', result, lambda path: json.loads((tmp_path / path.split('/')[-1]).read_text()), sources(recs))
    sheet = scientific_sheets(SimpleNamespace(mode='precise_edit', measurement_rows=rows))['Original CRISPResso2'][0]
    frac_col = sheet[0].index('fraction')
    elig_col = sheet[0].index('eligibility')
    excel_row = next(r for r in sheet[1:] if r[sheet[0].index('measurement')] == 'Prime-edited reference fraction')
    assert excel_row[frac_col] is None and excel_row[elig_col] == 'BLOCKED'


def test_new05_selective_readthrough_boundary_withholds_raw_exact_while_preserving_sci01(tmp_path):
    """Gemini NEW-05 (G-04A) + SCI-01: state-asymmetric read-through boundary triggers NOT_ASSESSABLE."""
    wt130 = pe_panel()[0].wt_sequence[:130]
    ins30 = 'GATTACAGGTGATTACAGGTGATTACAGGT'
    pe160 = wt130[:65] + ins30 + wt130[65:]
    target = pe_panel()[0].model_copy(update=dict(
        target_name='T1', copy_name='copy1', wt_sequence=wt130, prime_edited_sequence=pe160,
        pegRNA_spacer=wt130[40:60], pegRNA_extension=reverse_complement(pe160[50:105]),
    ))
    # 99 WT reads (130 bp + 20 nt adapter read-through with aperiodic 10-nt adapter overlap 'ACGTCTTGCA') + 1 PE read (150 nt <= 160 bp)
    pairs = []
    for _ in range(99):
        r1_seq = wt130 + 'AAAAAAAAAA' + 'ACGTCTTGCA'
        r2_oriented = 'ACGTCTTGCA' + 'CCCCCCCCCC' + wt130
        pairs.append((r1_seq, 'I' * 150, reverse_complement(r2_oriented), 'I' * 150))
    pairs.append((pe160[:150], 'I' * 150, reverse_complement(pe160[-150:]), 'I' * 150))
    prepared = _write_barcoded_pool(tmp_path / 'new05', pairs)
    m4 = collect_metrics(analysis_root=prepared, sample_id='1B', targets=[target], analysis_id='new05',
                         comparator_root=tmp_path / 'comp', runtime_digest=RUNTIME_DIGEST)
    assert m4.target_metrics.total_precise_pe.status == 'NOT_ASSESSABLE'
    assert m4.target_metrics.total_precise_pe.numerator is None
    assert m4.target_metrics.total_precise_pe.reason_codes == ['STATE_DEPENDENT_READTHROUGH_OBSERVABILITY']

    # SCI-01 regression: 10 WT (240 bp) + 5 PE+PE concatemers (480 bp) at 250-nt mates stays 0/10 REPORTABLE!
    t240 = pe_panel()[0]
    dimer = t240.prime_edited_sequence * 2
    sci01_pairs = []
    for _ in range(10):
        s = t240.wt_sequence
        sci01_pairs.append((s + 'AGCTAGCTAG', 'I' * 250, reverse_complement('CTAGCTAGCT' + s), 'I' * 250))
    for _ in range(5):
        sci01_pairs.append((dimer[:250], 'I' * 250, reverse_complement(dimer[-250:]), 'I' * 250))
    prep_sci01 = _write_barcoded_pool(tmp_path / 'sci01', sci01_pairs)
    m4_sci01 = collect_metrics(analysis_root=prep_sci01, sample_id='1B', targets=[t240], analysis_id='sci01',
                               comparator_root=tmp_path / 'comp2', runtime_digest=RUNTIME_DIGEST)
    assert m4_sci01.target_metrics.total_precise_pe.status == 'REPORTABLE'
    assert (m4_sci01.target_metrics.total_precise_pe.numerator, m4_sci01.target_metrics.total_precise_pe.denominator) == (0, 10)


def test_new06_terminal_overhang_microhomology_and_inserted_unknown_base(tmp_path):
    """Gemini NEW-06 (ADV-04A/B, ADV-05): terminal Reference_Sequence gaps, HiBiT microhomology, inserted N."""
    # 1. HiBiT 33-bp insertion with 3-bp 'AGC' microhomology + 5' Reference_Sequence overhang ('----' + pe):
    wt = 'GACACTCGCTATGAATCTCTGATTTACCCACTCTGCCAAACTCCAGCGCGGTCAGTTCCATCACCCTAAG'
    # wt[44:47] == 'AGC' and wt[47] == 'G' -> start insertion with 'A' so microhomology is 3 bp ('AGC')
    hibit = 'ATGAGCGGCTGGCGGCTGTTCAAGAAGATTAGC'  # ends with 'AGC', matching wt[44:47] == 'AGC'
    assert wt[44:47] == 'AGC'
    pe = wt[:47] + hibit + wt[47:]
    refs = {'Reference': {'sequence': wt}, 'Prime-edited': {'sequence': pe}}
    alleles = [
        {'Aligned_Sequence': wt, 'Reference_Sequence': wt, 'Reference_Name': 'Reference', '#Reads': '10'},
        {'Aligned_Sequence': pe, 'Reference_Sequence': pe, 'Reference_Name': 'Prime-edited', '#Reads': '7'},
        # ADV-04B: 4-bp 5' adapter overhang ('----' in Reference_Sequence) must go to unresolved_aligned!
        {'Aligned_Sequence': 'AAAA' + pe, 'Reference_Sequence': '----' + pe, 'Reference_Name': 'Prime-edited', '#Reads': '4'},
    ]
    ins_res = insertion_products(wt, pe, refs, alleles)
    assert ins_res is not None and ins_res['junction_microhomology_bp'] == 3
    assert ins_res['counts']['exact_WT'] == 10
    assert ins_res['counts']['exact_intended_insertion'] == 7
    assert ins_res['counts']['unresolved_aligned'] == 4

    # 2. ADV-05: inserted 'N' (ref_pos == -1) inside [105, 114] excluded as UNKNOWN_BASE_IN_SELECTED_INTERVAL,
    # whereas inserted 'N' outside [105, 114] (e.g. between 50 and 51) is NOT excluded:
    from m8_fixtures import WT
    nt = NucleaseTarget(analysis_mode='indel_nuclease', target_name='T1', copy_name='a',
                        wt_sequence=WT, quantification_window_coordinates='105-114')
    in_win_row = SimpleNamespace(authoritative_fields={
        'ref_positions': str(list(range(110)) + [-1] + list(range(110, len(WT)))),
        'Aligned_Sequence': WT[:110] + 'N' + WT[110:],
    })
    out_win_row = SimpleNamespace(authoritative_fields={
        'ref_positions': str(list(range(50)) + [-1] + list(range(50, len(WT)))),
        'Aligned_Sequence': WT[:50] + 'N' + WT[50:],
    })
    assert window_exclusion(in_win_row, nt) == 'UNKNOWN_BASE_IN_SELECTED_INTERVAL'
    assert window_exclusion(out_win_row, nt) is None


def test_new07_extension_polymorphism_disclosure_and_inclusive_derived_fraction(tmp_path):
    """Gemini NEW-07: extension_alleles emits QC disclosure note and Group-2 RTT-inclusive PE fraction."""
    result = SimpleNamespace(
        sample_id='bc001', target_id='ALSP',
        target_metrics=SimpleNamespace(
            target_crispresso_native_pe=SimpleNamespace(
                metric_name='target_crispresso_native_pe', numerator=None, denominator=None,
                status='BLOCKED', reason_codes=['PE_EXTENSION_LOCATION_UNSUPPORTED'],
                population_scope='target_all_prepared', copy_id=None,
            ),
            total_precise_pe=SimpleNamespace(
                metric_name='total_precise_pe', numerator=50, denominator=150,
                status='REPORTABLE', reason_codes=[], population_scope='target_all_prepared', copy_id=None,
                products=SimpleNamespace(exact_wt=100, exact_pe=50, denominator_exclusions=50, unresolved_unassessable=50),
            ),
        ),
        derived_metrics={}, copies={},
        anchor_evidence={
            'extension_alleles': {
                'copy2': {
                    'status': 'REPORTABLE', 'reason_codes': [],
                    'counts': {'exact_wt': 50, 'intended_snp_retained': 0, 'intended_snp_converted': 50,
                               'other_modification': 0, 'unresolved': 0},
                }
            }
        },
    )
    (tmp_path / 'result.json').write_text('{}')
    (tmp_path / 'native_runs.json').write_text(json.dumps({'sample_id': 'bc001', 'target_name': 'ALSP', 'runs': [], 'reasons': []}))
    doc = make_document(tmp_path, result)
    note = next(r for r in doc['rows'] if r['measurement_source'] == QC and r['measurement'] == 'Extension polymorphism product note')
    assert note['copy'] == 'copy2' and 'RTT-converted products' in note['definition']
    inc = next(r for r in doc['rows'] if r['measurement_source'] == DERIVED and r['measurement'] == 'Extension-inclusive intended PE fraction')
    assert (inc['numerator'], inc['denominator'], inc['fraction']) == (50, 100, 0.5)


def test_new08_and_claude_n03_n04_n05_retention_replay_and_parity_completeness(tmp_path, monkeypatch):
    """Gemini NEW-08 + Claude N-03/N-04/N-05: KeyboardInterrupt indexing, shasum fallback, parity completeness."""
    # 1. Claude N-05: reproduce.sh rejects ':' and falls back to shasum -a 256 when sha256sum is absent
    r1_bytes, r2_bytes = b'@r/1\nACGT\n+\nIIII\n', b'@r/2\nACGT\n+\nIIII\n'
    src = tmp_path / 'src'
    src.mkdir()
    (src / 'input_R1.fastq').write_bytes(r1_bytes)
    (src / 'input_R2.fastq').write_bytes(r2_bytes)
    script = reproduction_command(
        ['CRISPResso', '-r1', 'input_R1.fastq', '-r2', 'input_R2.fastq'],
        [('input_R1.fastq', sha256_file(src / 'input_R1.fastq')),
         ('input_R2.fastq', sha256_file(src / 'input_R2.fastq'))],
    )
    # Replace final docker exec with 'echo OK' to test shasum -a 256 fallback without launching container
    portable_probe = '\n'.join(script.splitlines()[:-1] + ['echo REPLAY_CHECKSUM_OK']) + '\n'
    (src / 'reproduce.sh').write_text(portable_probe)
    # Construct fake bin dir with shasum wrapper and no sha256sum
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for tool in ('cp', 'mkdir', 'printf', 'dirname', 'pwd', 'shasum', 'perl'):
        real = shutil.which(tool)
        if real:
            (bin_dir / tool).symlink_to(real)
    out_colon = subprocess.run(['/bin/sh', str(src / 'reproduce.sh'), str(tmp_path / 'a:b')],
                               env={'PATH': str(bin_dir)}, capture_output=True, text=True)
    assert out_colon.returncode == 2 and 'must not contain :' in out_colon.stderr
    if shutil.which('shasum'):
        out_ok = subprocess.run(['/bin/sh', str(src / 'reproduce.sh'), str(tmp_path / 'clean_out')],
                                env={'PATH': str(bin_dir)}, capture_output=True, text=True)
        assert out_ok.returncode == 0 and 'REPLAY_CHECKSUM_OK' in out_ok.stdout

    # 2. Gemini NEW-08 / Claude N-03: collect_parity.py fails closed when any completed managed run lacks a receipt
    spec = importlib.util.spec_from_file_location(
        'collect_parity', Path(__file__).resolve().parents[1] / 'docs/validation/remediation/collect_parity.py'
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    managed = tmp_path / 'managed'
    direct = tmp_path / 'direct'
    managed.mkdir()
    direct.mkdir()
    (managed / 'native_runs.json').write_text(json.dumps({
        'runs': [
            {'id': 'run1', 'execution_status': 'COMPLETED', 'sha256': {'info': 'a' * 64}},
            {'id': 'run2', 'execution_status': 'COMPLETED', 'sha256': {'info': 'b' * 64}},
        ]
    }))
    with pytest.raises(ValueError, match='Missing direct parity receipts'):
        list(mod.records('family', managed, direct))

    # 3. Claude N-04: BaseException (KeyboardInterrupt) in publish_metrics indexes completed native child
    from peanalyzer import workflow_publication
    plan_dir = tmp_path / 'ws'
    (plan_dir / 'analysis').mkdir(parents=True)
    r1_f = plan_dir / 'analysis/s1_R1.fq.gz'
    r2_f = plan_dir / 'analysis/s1_R2.fq.gz'
    with gzip.open(r1_f, 'wb') as f:
        f.write(r1_bytes)
    with gzip.open(r2_f, 'wb') as f:
        f.write(r2_bytes)
    sample_entry = {
        'pairs': 1,
        'files': {
            'r1': {'path': 's1_R1.fq.gz', 'sha256': sha256_file(r1_f), 'size_bytes': r1_f.stat().st_size},
            'r2': {'path': 's1_R2.fq.gz', 'sha256': sha256_file(r2_f), 'size_bytes': r2_f.stat().st_size},
        },
    }
    monkeypatch.setattr(
        'peanalyzer.analysis_verify.verify_analysis_output',
        lambda root: SimpleNamespace(root=Path(root), manifest={'samples': {'bc001': sample_entry}}, manifest_sha256='1' * 64),
    )
    monkeypatch.setattr(workflow_publication, 'resolve_executable',
                        lambda p: SimpleNamespace(path='CRISPResso', version='2.3.4', probe='CRISPResso 2.3.4'))
    def interrupted_runner(*, output, core, **kw):
        child_dir = Path(output) / 'comparator/copy1'
        child_dir.mkdir(parents=True)
        shutil.copyfile(r1_f, child_dir / 'input_R1.fastq.gz')
        shutil.copyfile(r2_f, child_dir / 'input_R2.fastq.gz')
        (child_dir / 'execution.json').write_text(json.dumps({
            'argv': ['CRISPResso', '-r1', 'input_R1.fastq.gz', '-r2', 'input_R2.fastq.gz', '--name', 'unrouted', '--output_folder', 'output'],
            'return_code': 1, 'reason_code': 'BACKEND_EXECUTION_FAILED',
        }))
        raise KeyboardInterrupt('simulated user interrupt after child wrote execution.json')
    fake_plan = SimpleNamespace(
        output=str(plan_dir), expected_samples=['bc001'], samples=[{'barcode_id': 'bc001', 'sample_role': 'experimental'}],
        normalized_options={'native_runs_contract': 'native-runs-v1'},
        backend_identity=SimpleNamespace(executable='CRISPResso'),
    )
    fake_node = SimpleNamespace(stage_id='metrics:bc001:T1', output_path='metrics/bc001/T1', sample_id='bc001', target_name='T1')
    with pytest.raises(KeyboardInterrupt):
        workflow_publication.publish_metrics(fake_plan, fake_node, interrupted_runner, targets=[pe_panel()[0]])
    attempt_out, = tmp_path.glob('.ws.metrics-attempt-*/output')
    assert (attempt_out / 'native_runs.json').is_file()
    assert (attempt_out / 'comparator/copy1/reproduce.sh').is_file()


def test_new09_and_claude_n02_controls_phantom_groups_resolution_and_pre_policy_archive(tmp_path):
    """Gemini NEW-09A/B/C & Claude N-02: Summary control exclusion, no phantom groups, resolution warning, PRE_POLICY_ARCHIVE."""
    # 1. NEW-09C: Dedicated NTC_blank condition produces ZERO phantom expected_sample_count=0 group summaries
    opts = m5_fixtures.dataset(tmp_path / 'm5', replicates=2, targets=('T1',))
    rows = m5_fixtures.read_samples(opts['samples_path'])
    for r in rows:
        r.setdefault('sample_role', 'experimental')
    ntc_row = dict(rows[0])
    ntc_row.update({
        'sample_name': 'NTC1', 'barcode_id': 'barcode-NTC1', 'editor': 'synthetic-editor',
        'treatment': 'NTC_blank', 'dpi': '6', 'biological_replicate': '1', 'block_id': '', 'paired': 'false',
        'sample_role': 'no_template_control',
    })
    if 'forward_barcode_id' in ntc_row and ntc_row['forward_barcode_id']:
        ntc_row['forward_barcode_id'] = 'F8'
    if 'reverse_barcode_id' in ntc_row and ntc_row['reverse_barcode_id']:
        ntc_row['reverse_barcode_id'] = 'RH'
    if 'forward_barcode_seq' in ntc_row and ntc_row['forward_barcode_seq']:
        ntc_row['forward_barcode_seq'] = 'TTTTTTTT'
    if 'reverse_barcode_seq' in ntc_row and ntc_row['reverse_barcode_seq']:
        ntc_row['reverse_barcode_seq'] = 'GGGGGGGG'
    rows.append(ntc_row)
    with opts['samples_path'].open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    ntc_path = tmp_path / 'm5/NTC1-T1.json'
    m5_fixtures.write_json(ntc_path, m5_fixtures.result_document('barcode-NTC1', 'T1', 90, 100))
    manifest_rows = [r[0] for r in list(csv.reader(opts['manifest_path'].read_text().splitlines()))[1:]]
    manifest_rows.append('NTC1-T1.json')
    m5_fixtures.write_manifest(opts['manifest_path'], manifest_rows)
    res = stats(**opts)
    assert all(g.condition.treatment != 'NTC_blank' and g.expected_sample_count > 0 for g in res.group_summaries)

    # 2. NEW-09B: n=2 vs 2 contrast retains REPORTABLE and honest BH q-value while flagging LIMITED_PERMUTATION_RESOLUTION
    c_res = next(c for c in res.contrasts if c.metric_name == 'target_crispresso_native_pe')
    assert c_res.status == 'REPORTABLE'
    assert c_res.minimum_attainable_p_value == pytest.approx(1 / 3)
    assert c_res.limited_statistical_resolution is True
    assert c_res.warnings == ['LIMITED_PERMUTATION_RESOLUTION']
    spec = build_report_spec(res)
    assert spec['pre_policy_archive'] is False
    html = render_html(spec, 'a' * 64, {s['figure_id']: '<svg xmlns="http://www.w3.org/2000/svg"/>' for s in spec['series'] + spec['effects']})
    assert 'LIMITED_PERMUTATION_RESOLUTION' in html
    assert 'PRE_POLICY_ARCHIVE' not in html

    # 3. Claude N-02: Pre-policy archive loads read-only with PRE_POLICY_ARCHIVE warning in report
    pre_raw = res.model_dump(mode='json')
    del pre_raw['provenance']['invocation_parameters']['biological_role_policy']
    for c in pre_raw['contrasts']:
        for k in ('minimum_attainable_p_value', 'limited_statistical_resolution', 'warnings'):
            c.pop(k, None)
    pre_model = StatisticsResult.model_validate(pre_raw)
    frozen_json = pre_model.model_dump_json()
    pre_spec = build_report_spec(pre_model)
    assert pre_spec['pre_policy_archive'] is True
    pre_html = render_html(pre_spec, 'b' * 64, {s['figure_id']: '<svg xmlns="http://www.w3.org/2000/svg"/>' for s in pre_spec['series'] + pre_spec['effects']})
    assert 'PRE_POLICY_ARCHIVE' in pre_html
    assert pre_model.model_dump_json() == frozen_json

    # 4. NEW-09A: Contaminated pcr_negative_control (90%) identified as QC only and retained in Control and technical QC
    wb_dir = tmp_path / 'wb'
    wb_dir.mkdir()
    src = Source(artifact_id='m', name='metrics/result.json', sha256='c' * 64, size_bytes='1', kind='json', downloadable=True)
    def mk_obs(sid, sname, role, bio_ok, metric, num, den):
        return SimpleNamespace(
            sample_id=sid, sample_name=sname, sample_role=role, biological_eligible=bio_ok,
            metric_name=metric, copy_name=None, routing_conditioned=False, target='T1',
            policy_id=None, status='REPORTABLE', numerator=str(num), denominator=str(den),
            fraction=num / den, reasons=[], source=src, biological_replicate='1', block_id=None, paired=False,
        )
    view = SimpleNamespace(
        mode='precise_edit', targets=['T1'], label='Study', snapshot_id='d' * 64,
        observations=[
            mk_obs('1A', 'Bio1', 'experimental', True, 'target_crispresso_native_pe', 10, 100),
            mk_obs('1A', 'Bio1', 'experimental', True, 'total_precise_pe', 8, 100),
            mk_obs('2A', 'Blank_NTC', 'pcr_negative_control', False, 'target_crispresso_native_pe', 90, 100),
            mk_obs('2A', 'Blank_NTC', 'pcr_negative_control', False, 'total_precise_pe', 90, 100),
        ],
        measurement_rows=[], scientific_panels=[], groups=[], contrasts=[],
    )
    plan = SimpleNamespace(samples=[
        {'sample_name': 'Bio1', 'barcode_id': '1A', 'sample_role': 'experimental'},
        {'sample_name': 'Blank_NTC', 'barcode_id': '2A', 'sample_role': 'pcr_negative_control'},
    ])
    write_summary(wb_dir, view, plan)
    verify_summary(wb_dir, view, plan)
    book = load_workbook(wb_dir / FILENAME, read_only=True)
    try:
        summary_rows = list(book['Summary'].values)
        assert [r[0] for r in summary_rows[1:]] == ['Bio1', 'Blank_NTC']
        assert summary_rows[2][4] == 'pcr_negative_control' and 'QC only' in summary_rows[2][10]
        qc_rows = list(book['Control and technical QC'].values)
        assert any(r[0] == 'Blank_NTC' and r[2] == 'pcr_negative_control' and r[3] is False for r in qc_rows[1:])
    finally:
        book.close()
