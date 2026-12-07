"""Round 4 final integration tests: native isolation closure, Standard profile usability,
aligned-site two-substitution calling, single-reference nuclease Standard profile,
GUI profile selection/validation, recovery preservation, and call-graph verification.
"""
from __future__ import annotations

import copy
import csv
import io
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest

import peanalyzer.backend.metrics as backend_metrics
import peanalyzer.measurement_exports as measurement_exports
import peanalyzer.metrics.production as production
import peanalyzer.nuclease.backend as nuclease_backend
from m7_fixtures import fixture as pe_fixture, write_csv
from m8_fixtures import fixture as nuclease_fixture, target as nuclease_target
from peanalyzer import workflow as w
from peanalyzer.backend.metrics import MetricContractError, allele_table_categories
from peanalyzer.backend.native_runs import CORE, verify_native_runs, write_native_runs
from peanalyzer.backend.pooled import Executable
from peanalyzer.docker_runtime import IMAGE
from peanalyzer.gui.drafts import DraftStore, SetupReferences
from peanalyzer.gui.projection import project
from peanalyzer.gui.setup_models import DraftContent, DraftPatch, PETargetDraft
from peanalyzer.gui.summary_workbook import verify_summary, write_summary
from peanalyzer.gui.workspace import WorkspaceStore
from peanalyzer.measurement_exports import DERIVED, NATIVE, QC, make_document
from peanalyzer.metrics import MetricResult, collect_metrics
from peanalyzer.schemas import Target
from peanalyzer.workflow_models import Plan, StageManifest
from peanalyzer.gui.recovery import inspect as inspect_recovery
from peanalyzer.workflow_recovery import options_from_plan
from peanalyzer.workflow_sites import verify_workflow_sites
from peanalyzer.workflow_storage import WorkflowError
from test_m4 import archive, collect, panel  # noqa: F401
from test_r3_native_isolation import (
    COPY_EXACT,
    COPY_NATIVE,
    EXACT_BASELINE,
    Injected,
    NATIVE_BASELINE,
    NotCalled,
    add_receipts,
    assert_native_intact,
    boom,
    export_cell,
    forbid,
    ratio,
)

NUCLEASE_EVIDENCE = Path(__file__).resolve().parents[1] / 'docs/validation/m81/allele-probe'

FORBIDDEN_STANDARD_CALLS = frozenset({
    'prepared_products',
    'prepared_evidence',
    'assess_pair',
    'oriented_pair',
    'reconstruct_product',
    'population_observability',
    'route_analysis',
    'route_pair',
    'copy_routing_eligibility',
    'verify_routing_output',
    'measure_sample',
    'mate_call',
    'marker_copy',
    'full_call',
    'aligned_products',
    'aligned_evidence',
    'run_confident_core',
    'run_extension',
    'read_extension',
    'write_workflow_sites',
    'run_multicopy_metrics',
    '_multiple_references',
})


def trace_peanalyzer_calls(fn):
    """Run ``fn()`` under ``sys.setprofile`` and return ``(result, set_of_called_function_names)``."""
    called: set[str] = set()
    previous = sys.getprofile()

    def profiler(frame, event, arg):
        if event == 'call':
            module = frame.f_globals.get('__name__', '')
            if module.startswith('peanalyzer'):
                called.add(frame.f_code.co_name)

    sys.setprofile(profiler)
    try:
        out = fn()
    finally:
        sys.setprofile(previous)
    return out, called


# ---------------------------------------------------------------------------
# 1. exact_haplotypes fault isolation & allele-table category summaries
# ---------------------------------------------------------------------------

def test_exact_haplotypes_failure_preserves_native_and_raw_pair_results(archive, monkeypatch):
    monkeypatch.setattr(backend_metrics, 'exact_haplotypes', boom)
    result = collect(archive)
    assert_native_intact(result)
    assert ratio(result.target_metrics.target_crispresso_native_pe) == NATIVE_BASELINE
    assert ratio(result.target_metrics.total_precise_pe) == EXACT_BASELINE
    for copy_name in ('copy1', 'copy2'):
        row = result.copies[copy_name]
        assert (row.native.status, ratio(row.native)) == ('REPORTABLE', COPY_NATIVE[copy_name])
        assert (row.precise.status, row.precise.reason_codes) == ('BLOCKED', ['ALLELE_EXACT_INTERPRETATION_FAILED'])
    failures = result.anchor_evidence['supplementary_failures']
    assert set(failures) == {
        f'{scope}/{copy_name}/exact_haplotypes'
        for scope in ('anchors', 'copies')
        for copy_name in ('copy1', 'copy2')
    }
    assert {f['reason_code'] for f in failures.values()} == {'ALLELE_EXACT_INTERPRETATION_FAILED'}
    assert {f['error_type'] for f in failures.values()} == {'Injected'}
    assert all(m['exact_haplotype'] is None for m in result.anchor_evidence['backend_metrics'].values())


def test_exact_haplotypes_failure_in_single_copy_export_keeps_native_and_blocks_only_derived(archive, tmp_path, monkeypatch):
    root = tmp_path / 'run'
    shutil.copytree(archive, root)
    add_receipts(root)
    monkeypatch.setattr(backend_metrics, 'exact_haplotypes', boom)
    single_target = [panel()[0]]
    shutil.rmtree(root / 'comparator/copy2')
    result = collect_metrics(
        analysis_root=root / 'analysis',
        sample_id='1B',
        targets=single_target,
        analysis_id='single-exact-fail',
        comparator_root=root / 'comparator',
        runtime_digest=production.RUNTIME_DIGEST,
        analysis_profile='standard',
    )
    native = result.target_metrics.target_crispresso_native_pe
    assert native.status == 'REPORTABLE' and ratio(native) == NATIVE_BASELINE
    cell = tmp_path / 'cell'
    cell.mkdir()
    shutil.copytree(root / 'comparator', cell / 'comparator')
    (cell / 'result.json').write_text(result.model_dump_json(indent=2))
    sample = json.loads((root / 'analysis/analysis_manifest.json').read_text())['samples']['1B']
    write_native_runs(cell, '1B', result.target_id, single_target, sample)
    verify_native_runs(cell, '1B', result.target_id, single_target, sample)
    doc = make_document(cell, result)
    native_rows = [r for r in doc['rows'] if r['measurement'] == 'Prime-edited reference fraction']
    assert len(native_rows) == 1 and native_rows[0]['eligibility'] == 'REPORTABLE'
    assert (native_rows[0]['numerator'], native_rows[0]['denominator']) == NATIVE_BASELINE
    derived_exact = next(r for r in doc['rows'] if r['measurement'] == 'CRISPResso allele exact intended PE fraction')
    assert derived_exact['measurement_source'] == DERIVED
    assert derived_exact['eligibility'] == 'BLOCKED'
    assert derived_exact['reasons'] == ['ALLELE_EXACT_INTERPRETATION_FAILED']
    unavailable = [r for r in doc['rows'] if r['measurement'] == 'Supplementary measurement unavailable']
    assert any(r['reasons'] == ['ALLELE_EXACT_INTERPRETATION_FAILED'] for r in unavailable)


def test_genuine_counter_tamper_still_fails_closed_after_exact_haplotypes_isolation(archive, tmp_path):
    root = tmp_path / 'run'
    shutil.copytree(archive, root)
    info = root / 'comparator/copy1/output/CRISPResso_on_unrouted/CRISPResso2_info.json'
    data = json.loads(info.read_text())
    data['running_info']['alignment_stats']['N_TOT_READS'] += 1
    info.write_text(json.dumps(data))
    with pytest.raises(MetricContractError) as exc:
        backend_metrics.parse_child(info.parent, routed_pairs=125, one_input_record_per_pair=True)
    assert exc.value.code == 'BACKEND_COUNTER_RECONCILIATION_FAILED'


def test_allele_table_categories_partition_and_standard_export_isolation(archive, tmp_path, monkeypatch):
    # Verify exact category partition on synthetic two-substitution CRISPResso allele table.
    wt = 'A' * 20 + 'C' + 'G' * 10 + 'T' + 'A' * 20
    pe = 'A' * 20 + 'G' + 'G' * 10 + 'C' + 'A' * 20
    run_dir = tmp_path / 'synthetic_run'
    run_dir.mkdir()
    table_name = 'Alleles_frequency_table.txt'
    rows = [
        # exact_wt: 10
        dict(Aligned_Sequence=wt, Reference_Sequence=wt, Reference_Name='Reference', Read_Status='UNMODIFIED',
             n_deleted='0', n_inserted='0', n_mutated='0', **{'#Reads': '10', '%Reads': '25.0'}),
        # exact_intended_product: 8
        dict(Aligned_Sequence=pe, Reference_Sequence=pe, Reference_Name='Prime-edited', Read_Status='UNMODIFIED',
             n_deleted='0', n_inserted='0', n_mutated='0', **{'#Reads': '8', '%Reads': '20.0'}),
        # partial_intended_substitution (only first site edited, aligned to Reference as MODIFIED): 5
        dict(Aligned_Sequence='A' * 20 + 'G' + 'G' * 10 + 'T' + 'A' * 20, Reference_Sequence=wt,
             Reference_Name='Reference', Read_Status='MODIFIED',
             n_deleted='0', n_inserted='0', n_mutated='1', **{'#Reads': '5', '%Reads': '12.5'}),
        # complete_intended_with_additional_modification (both sites + 1 extra SNP): 4
        dict(Aligned_Sequence='C' + pe[1:], Reference_Sequence=pe,
             Reference_Name='Prime-edited', Read_Status='MODIFIED',
             n_deleted='0', n_inserted='0', n_mutated='1', **{'#Reads': '4', '%Reads': '10.0'}),
        # additional_modification_only (deletion without intended sites): 6
        dict(Aligned_Sequence='A' * 19 + '-' + wt[20:], Reference_Sequence=wt,
             Reference_Name='Reference', Read_Status='MODIFIED',
             n_deleted='1', n_inserted='0', n_mutated='0', **{'#Reads': '6', '%Reads': '15.0'}),
        # unresolved_or_excluded (AMBIGUOUS): 7
        dict(Aligned_Sequence=wt, Reference_Sequence=wt,
             Reference_Name='AMBIGUOUS_Reference', Read_Status='UNMODIFIED',
             n_deleted='0', n_inserted='0', n_mutated='0', **{'#Reads': '7', '%Reads': '17.5'}),
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()), delimiter='\t')
    writer.writeheader()
    writer.writerows(rows)
    with zipfile.ZipFile(run_dir / 'Alleles_frequency_table.zip', 'w') as zf:
        zf.writestr(table_name, buf.getvalue())
    info_path = run_dir / 'CRISPResso2_info.json'
    info_path.write_text(json.dumps({
        'running_info': {
            'allele_frequency_table_zip_filename': 'Alleles_frequency_table.zip',
            'allele_frequency_table_filename': table_name,
            'alignment_stats': {'N_CACHED_ALN': 40, 'N_COMPUTED_ALN': 0, 'N_CACHED_NOTALN': 0, 'N_COMPUTED_NOTALN': 0, 'N_TOT_READS': 40},
        },
        'results': {
            'refs': {
                'Reference': {'sequence': wt},
                'Prime-edited': {'sequence': pe},
            },
            'alignment_stats': {
                'counts_total': {'Reference': 21, 'Prime-edited': 12},
                'counts_ambiguous': {'Reference\tPrime-edited': 7},
                'counts_discarded': {'Reference': 0, 'Prime-edited': 0},
            },
        },
    }))
    summary = allele_table_categories(info_path)
    assert summary == {
        'exact_wt': 10,
        'exact_intended_product': 8,
        'partial_intended_substitution': 5,
        'partial_intended_with_additional_modification': 0,
        'complete_intended_with_additional_modification': 4,
        'additional_modification_only': 6,
        'unresolved_or_excluded': 7,
    }
    assert sum(summary.values()) == 40

    # Verify Standard export emits Allele table rows and isolates allele_table_categories failures.
    root = tmp_path / 'std_export'
    shutil.copytree(archive, root)
    add_receipts(root)
    result = collect(root, analysis_profile='standard', routing_root=None, copy_roots=None)
    (tmp_path / 'ok_cell').mkdir()
    doc = export_cell(root, result, tmp_path / 'ok_cell')
    cat_rows = [r for r in doc['rows'] if r['measurement'].startswith('Allele table · ')]
    assert cat_rows and all(r['measurement_source'] == DERIVED and r['eligibility'] == 'REPORTABLE' for r in cat_rows)

    monkeypatch.setattr(backend_metrics, 'allele_table_categories', boom)
    (tmp_path / 'fail_cell').mkdir()
    doc_fail = export_cell(root, result, tmp_path / 'fail_cell')
    assert not [r for r in doc_fail['rows'] if r['measurement'].startswith('Allele table · ')]
    assert all(r['eligibility'] == 'REPORTABLE' for r in doc_fail['rows'] if r['measurement'] == 'Prime-edited reference fraction')
    unavailable = [r for r in doc_fail['rows'] if r['measurement'] == 'Supplementary measurement unavailable']
    assert any(r['reasons'] == ['ALLELE_PRODUCT_INTERPRETATION_FAILED'] for r in unavailable)


# ---------------------------------------------------------------------------
# 2. Standard profile two-substitution aligned-site calling + setprofile proof
# ---------------------------------------------------------------------------

def _two_sub_targets():
    base = panel()
    updated = []
    for t in base:
        pe_list = list(t.prime_edited_sequence)
        # Introduce a second intended substitution 4 bp downstream of the first edit in both copies.
        diff_pos = next(i for i, (a, b) in enumerate(zip(t.wt_sequence, t.prime_edited_sequence)) if a != b)
        second = diff_pos + 4
        assert base[0].wt_sequence[second] == base[1].wt_sequence[second]
        pe_list[second] = 'G' if t.wt_sequence[second] != 'G' else 'T'
        ext_start = diff_pos - 6
        ext_end = second + 6
        # pegRNA extension is reverse complement of prime_edited_sequence[ext_start:ext_end] depending on strand;
        # keep explicit quantification window and valid pegRNA extension matching existing orientation.
        from peanalyzer.schemas import reverse_complement
        # Check orientation of existing spacer on WT:
        if t.pegRNA_spacer in t.wt_sequence:
            nick = t.wt_sequence.index(t.pegRNA_spacer) + len(t.pegRNA_spacer) - 3
            pbs = t.wt_sequence[nick - 10:nick]
            rtt = ''.join(pe_list)[nick:second + 8]
            ext = reverse_complement(pbs + rtt)
        else:
            rc_spacer = reverse_complement(t.pegRNA_spacer)
            nick = t.wt_sequence.index(rc_spacer) + 3
            pbs = reverse_complement(t.wt_sequence[nick:nick + 10])
            rtt = reverse_complement(''.join(pe_list)[ diff_pos - 8:nick ])
            ext = reverse_complement(t.pegRNA_extension)  # fallback if needed
        updated.append(Target.model_validate({
            **t.model_dump(),
            'prime_edited_sequence': ''.join(pe_list),
            'pegRNA_extension': ext,
        }))
    return updated


def test_standard_two_substitution_runs_aligned_sites_with_zero_raw_pair_calls(archive, tmp_path, monkeypatch):
    targets = _two_sub_targets()
    events = []

    def offline_comparator(analysis, sample, t_list, output, core, **kwargs):
        events.append('comparator')
        shutil.copytree(archive / 'comparator', output)
        return {'anchor_failures': {}}

    def offline_multi_wt(verified, sample_id, t_list, core, runtime_digest, output):
        events.append('multi_wt')

    def offline_core_sites(*, targets, r1, r2, input_pairs, core, runtime_digest, output):
        from peanalyzer.backend.intended_sites import read_core_sites
        events.append('core_sites')
        output.mkdir(parents=True)
        child = output / 'CRISPResso_on_sites'
        child.mkdir()
        base_args = copy.deepcopy(json.loads((NUCLEASE_EVIDENCE / 'CRISPResso2_info.json').read_text())['running_info']['args']['value'])
        ordered = [t.copy_name for t in targets]
        base_args.update(
            fastq_r1='input_R1.fastq.gz',
            fastq_r2='input_R2.fastq.gz',
            amplicon_seq=','.join(t.wt_sequence for t in targets),
            amplicon_name=','.join(ordered),
            quantification_window_coordinates='',
            write_detailed_allele_table=True,
            expand_ambiguous_alignments=False,
            assign_ambiguous_alignments_to_first_reference=False,
        )
        # copy1: 20 WT, 6 A_only, 12 AB (38 total: 20 UNMODIFIED, 18 MODIFIED)
        # copy2: 15 WT, 4 B_only, 10 AB (29 total: 15 UNMODIFIED, 14 MODIFIED)
        # total aligned = 67 (out of 105 preprocessed, 125 input_pairs)
        t0, t1 = targets[0], targets[1]
        diffs0 = [i for i, (a, b) in enumerate(zip(t0.wt_sequence, t0.prime_edited_sequence)) if a != b]
        diffs1 = [i for i, (a, b) in enumerate(zip(t1.wt_sequence, t1.prime_edited_sequence)) if a != b]
        a_only_seq = t0.wt_sequence[:diffs0[0]] + t0.prime_edited_sequence[diffs0[0]] + t0.wt_sequence[diffs0[0] + 1:]
        b_only_seq = t1.wt_sequence[:diffs1[1]] + t1.prime_edited_sequence[diffs1[1]] + t1.wt_sequence[diffs1[1] + 1:]
        allele_rows = [
            dict(Aligned_Sequence=t0.wt_sequence, Reference_Sequence=t0.wt_sequence, Reference_Name=t0.copy_name,
                 Read_Status='UNMODIFIED', n_deleted='0', n_inserted='0', n_mutated='0', **{'#Reads': '20', '%Reads': '29.85'}),
            dict(Aligned_Sequence=a_only_seq, Reference_Sequence=t0.wt_sequence, Reference_Name=t0.copy_name,
                 Read_Status='MODIFIED', n_deleted='0', n_inserted='0', n_mutated='1', **{'#Reads': '6', '%Reads': '8.96'}),
            dict(Aligned_Sequence=t0.prime_edited_sequence, Reference_Sequence=t0.wt_sequence, Reference_Name=t0.copy_name,
                 Read_Status='MODIFIED', n_deleted='0', n_inserted='0', n_mutated='2', **{'#Reads': '12', '%Reads': '17.91'}),
            dict(Aligned_Sequence=t1.wt_sequence, Reference_Sequence=t1.wt_sequence, Reference_Name=t1.copy_name,
                 Read_Status='UNMODIFIED', n_deleted='0', n_inserted='0', n_mutated='0', **{'#Reads': '15', '%Reads': '22.39'}),
            dict(Aligned_Sequence=b_only_seq, Reference_Sequence=t1.wt_sequence, Reference_Name=t1.copy_name,
                 Read_Status='MODIFIED', n_deleted='0', n_inserted='0', n_mutated='1', **{'#Reads': '4', '%Reads': '5.97'}),
            dict(Aligned_Sequence=t1.prime_edited_sequence, Reference_Sequence=t1.wt_sequence, Reference_Name=t1.copy_name,
                 Read_Status='MODIFIED', n_deleted='0', n_inserted='0', n_mutated='2', **{'#Reads': '10', '%Reads': '14.93'}),
        ]
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(allele_rows[0].keys()), delimiter='\t')
        writer.writeheader()
        writer.writerows(allele_rows)
        with zipfile.ZipFile(child / 'Alleles_frequency_table.zip', 'w') as zf:
            zf.writestr('Alleles_frequency_table.txt', buf.getvalue())
        (child / 'CRISPResso_mapping_statistics.txt').write_text(
            'READS IN INPUTS\tREADS AFTER PREPROCESSING\tREADS ALIGNED\tN_CACHED_ALN\tN_COMPUTED_ALN\tN_CACHED_NOTALN\tN_COMPUTED_NOTALN\n'
            f'{input_pairs}\t105\t67\t67\t0\t38\t0\n'
        )
        (child / 'CRISPResso_quantification_of_editing_frequency.txt').write_text(
            'Amplicon\tUnmodified%\tModified%\tReads_in_input\tReads_aligned_all_amplicons\tReads_aligned\tUnmodified\tModified\tDiscarded\tInsertions\tDeletions\tSubstitutions\n'
            f'{t0.copy_name}\t52.63\t47.37\t{input_pairs}\t67\t38\t20\t18\t0\t0\t0\t18\n'
            f'{t1.copy_name}\t51.72\t48.28\t{input_pairs}\t67\t29\t15\t14\t0\t0\t0\t14\n'
        )
        info = {
            'running_info': {
                'version': '2.3.4',
                'end_time_string': '2026-12-02 00:00:00',
                'args': {'_type': 'argparse.Namespace', 'value': base_args},
                'mapping_stats_filename': 'CRISPResso_mapping_statistics.txt',
                'quant_of_editing_freq_filename': 'CRISPResso_quantification_of_editing_frequency.txt',
                'allele_frequency_table_zip_filename': 'Alleles_frequency_table.zip',
                'allele_frequency_table_filename': 'Alleles_frequency_table.txt',
                'alignment_stats': {'N_TOT_READS': 105, 'N_CACHED_ALN': 67, 'N_COMPUTED_ALN': 0, 'N_CACHED_NOTALN': 38, 'N_COMPUTED_NOTALN': 0},
            },
            'results': {
                'ref_names': ordered,
                'refs': {
                    t0.copy_name: {'sequence': t0.wt_sequence, 'include_idxs': list(range(len(t0.wt_sequence))),
                                   'gap_incentive': [0] * (len(t0.wt_sequence) + 1)},
                    t1.copy_name: {'sequence': t1.wt_sequence, 'include_idxs': list(range(len(t1.wt_sequence))),
                                   'gap_incentive': [0] * (len(t1.wt_sequence) + 1)},
                },
                'alignment_stats': {
                    'counts_total': {t0.copy_name: 38, t1.copy_name: 29},
                    'counts_unmodified': {t0.copy_name: 20, t1.copy_name: 15},
                    'counts_modified': {t0.copy_name: 18, t1.copy_name: 14},
                    'counts_discarded': {t0.copy_name: 0, t1.copy_name: 0},
                    'counts_ambiguous': {},
                    'class_counts': {t0.copy_name: 38, t1.copy_name: 29},
                },
            },
        }
        (child / 'CRISPResso2_info.json').write_text(json.dumps(info))
        from peanalyzer.demux_verify import sha256_file
        exec_doc = {
            'status': 'completed',
            'runtime_digest': runtime_digest,
            'return_code': 0,
            'input_sha256': [sha256_file(r1), sha256_file(r2)],
            'native_directory': 'CRISPResso_on_sites',
        }
        (output / 'execution.json').write_text(json.dumps(exec_doc))
        report = read_core_sites(child, targets, expected_input_pairs=input_pairs)
        report['execution'] = exec_doc
        (output / 'aligned_site_counts.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
        return report

    monkeypatch.setattr(production, 'run_comparator', offline_comparator)
    monkeypatch.setattr('peanalyzer.backend.conventional.run_conventional_panel', offline_multi_wt)
    monkeypatch.setattr('peanalyzer.workflow_sites.run_core_sites', offline_core_sites)
    forbid(monkeypatch, [n for n in ('prepared_products', 'prepared_evidence', 'population_observability',
                                     'aligned_products', 'aligned_evidence', 'verify_routing_output',
                                     'read_extension', 'run_extension')])
    monkeypatch.setattr('peanalyzer.workflow_sites.write_workflow_sites',
                        lambda **k: (_ for _ in ()).throw(NotCalled('write_workflow_sites')))
    monkeypatch.setattr('peanalyzer.haplotypes.measure_sample',
                        lambda *a, **k: (_ for _ in ()).throw(NotCalled('measure_sample')))

    out = tmp_path / 'std_2sub'
    result, called = trace_peanalyzer_calls(
        lambda: production.run_metrics(
            analysis_root=archive / 'analysis',
            sample_id='1B',
            targets=targets,
            analysis_id='std-2sub',
            output=out,
            core=Executable('/test/core', '2.3.4', {}),
            runtime_digest=production.RUNTIME_DIGEST,
            analysis_profile='standard',
        )
    )
    assert events == ['comparator', 'core_sites']
    assert not (called & FORBIDDEN_STANDARD_CALLS), f'Forbidden calls in Standard: {called & FORBIDDEN_STANDARD_CALLS}'
    assert (out / 'intended_sites.json').exists()
    verify_workflow_sites(out, result, targets, require_canonical=True, expected_profile='standard')
    doc = json.loads((out / 'intended_sites.json').read_text())
    assert doc['analysis_profile'] == 'standard'
    assert doc['raw_pair_site_analysis']['reason_codes'] == ['ADVANCED_ANALYSIS_NOT_REQUESTED']
    assert doc['backend']['combined']['double_edit']['numerator'] == 22

    from peanalyzer.site_statistics import site_observations
    from peanalyzer.statistical_models import BiologicalSample
    bio_sample = BiologicalSample(
        sample_name='s1', editor='PE', treatment='T', dpi=6,
        biological_replicate='1', paired=False, block_id=None,
        sample_role='experimental',
    )
    obs = site_observations(result, bio_sample, out / 'result.json', out, {}, {})
    core_obs = [row for row in obs if '.core_alleles.' in row.metric_name]
    raw_obs = [row for row in obs if '.core_alleles.' not in row.metric_name]
    assert core_obs and all(row.status == 'REPORTABLE' for row in core_obs)
    assert any(row.metric_name == 'intended_sites.core_alleles.double_edit' and row.numerator == 22 for row in core_obs)
    assert raw_obs and all(row.status == 'NOT_ASSESSABLE' and row.reason_codes == ['ADVANCED_ANALYSIS_NOT_REQUESTED']
                           for row in raw_obs)


# ---------------------------------------------------------------------------
# 3. Single-reference Indel / Nuclease under Standard + setprofile proof
# ---------------------------------------------------------------------------

def _install_offline_nuclease_subprocess(monkeypatch):
    probe_info = json.loads((NUCLEASE_EVIDENCE / 'CRISPResso2_info.json').read_text())
    real_run = subprocess.run

    def fake_run(argv, *args, **kwargs):
        if not (isinstance(argv, (list, tuple)) and '--name' in argv and argv[argv.index('--name') + 1] == 'nuclease'):
            return real_run(argv, *args, **kwargs)
        stage = Path(kwargs['cwd'])
        stderr = kwargs['stderr']
        child = stage / 'output/CRISPResso_on_nuclease'
        child.mkdir(parents=True)
        for name in ('Alleles_frequency_table.zip', 'CRISPResso_mapping_statistics.txt',
                     'CRISPResso_quantification_of_editing_frequency.txt'):
            shutil.copyfile(NUCLEASE_EVIDENCE / name, child / name)
        qwc = argv[argv.index('--quantification_window_coordinates') + 1]
        wt_seq = argv[argv.index('--amplicon_seq') + 1]
        from peanalyzer.nuclease.targets import intervals
        idxs = sorted(p for a, b in intervals(qwc, len(wt_seq)) for p in range(a, b + 1))
        info = copy.deepcopy(probe_info)
        info['running_info']['args']['value']['fastq_r1'] = 'input_R1.fastq.gz'
        info['running_info']['args']['value']['fastq_r2'] = 'input_R2.fastq.gz'
        info['running_info']['args']['value']['amplicon_seq'] = wt_seq
        info['running_info']['args']['value']['quantification_window_coordinates'] = qwc
        info['results']['refs']['Reference']['sequence'] = wt_seq
        info['results']['refs']['Reference']['include_idxs'] = {'_type': 'np.ndarray', 'value': idxs}
        (child / 'CRISPResso2_info.json').write_text(json.dumps(info))
        receipt = 'PEAnalyzer pinned Docker receipt ' + json.dumps(dict(image=IMAGE, argv=argv[1:], core=CORE)) + '\n'
        stderr.write(receipt)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(nuclease_backend.subprocess, 'run', fake_run)


@pytest.mark.parametrize('window_mode', ['explicit', 'W1', 'W2', 'W3', 'W4'])
def test_standard_single_reference_nuclease_workflow_and_callgraph(tmp_path, monkeypatch, window_mode):
    options = nuclease_fixture(tmp_path / f'inputs_{window_mode}')
    if window_mode == 'explicit':
        t = nuclease_target(nuclease_profile=None, tigr_target_sequence=None, quantification_window_coordinates='104-113')
    else:
        t = nuclease_target(tigr_window=window_mode)
    write_csv(options['targets'], list(t.model_dump()), [t.model_dump()])
    core = tmp_path / f'CRISPResso_{window_mode}'
    core.write_text('#!/bin/sh\nprintf "CRISPResso 2.3.4\\n"\n')
    core.chmod(0o755)
    options['crispresso'] = str(core)
    options['runtime_digest'] = IMAGE
    _install_offline_nuclease_subprocess(monkeypatch)

    _, called = trace_peanalyzer_calls(
        lambda: w.execute_workflow(**options, analysis_profile='standard')
    )
    assert not (called & FORBIDDEN_STANDARD_CALLS), f'Forbidden calls in Standard nuclease: {called & FORBIDDEN_STANDARD_CALLS}'
    w.verify_workflow_output(options['output'])

    plan = w.load(options['output'] / 'workflow/plan.json', Plan)
    assert plan.normalized_options['analysis_profile'] == 'standard'
    for node in [n for n in plan.nodes if n.stage_kind == 'metrics']:
        exec_doc = json.loads((options['output'] / node.output_path / 'execution.json').read_text())
        assert exec_doc['analysis_profile'] == 'standard'
        meas_doc = json.loads((options['output'] / node.output_path / 'measurements.json').read_text())
        assert any(r['measurement'] == 'Analysis profile' and r['observation'] == 'standard' and r['eligibility'] == 'PASS'
                   for r in meas_doc['rows'])

    ws_store = WorkspaceStore([(None, options['output'])])
    reg = ws_store.catalog()[0]
    view = ws_store.open(reg.registration_id)
    assert view.analysis_profile == 'standard'
    assert view.mode == 'indel_nuclease'
    assert any(f.name == 'analysis_profile' and json.loads(f.value) == 'standard' for f in view.provenance)


def test_standard_rejects_multicopy_nuclease_and_rtt_polymorphic_pe(tmp_path):
    # Multi-copy nuclease rejected in Standard, accepted in Advanced.
    nuc_opts = nuclease_fixture(tmp_path / 'nuc_multi')
    core = tmp_path / 'CRISPResso'
    core.write_text('#!/bin/sh\nprintf "CRISPResso 2.3.4\\n"\n')
    core.chmod(0o755)
    nuc_opts['crispresso'] = str(core)
    t1 = nuclease_target(copy_name='copy1').model_dump()
    t2 = nuclease_target(copy_name='copy2', wt_sequence='C' + nuclease_target().wt_sequence[1:]).model_dump()
    write_csv(nuc_opts['targets'], list(t1), [t1, t2])
    with pytest.raises(WorkflowError) as exc:
        w.build_workflow_plan(**nuc_opts, analysis_profile='standard')
    assert exc.value.code == 'INVALID_OPTIONS'
    assert 'multi-copy' in str(exc.value).lower() or 'advanced' in str(exc.value).lower()
    assert len(w.build_workflow_plan(**nuc_opts, analysis_profile='advanced').targets) == 2

    # RTT copy-polymorphic PE (ALSP-like) rejected in Standard, accepted in Advanced.
    pe_opts = pe_fixture(tmp_path / 'pe_poly', samples=2, reads=2)
    pe_opts['crispresso'] = str(core)
    rows = list(csv.DictReader(pe_opts['targets'].open()))
    # Mutate one base inside copy2's RTT template region on both WT and PE so copy1 and copy2 differ inside RTT.
    wt1 = rows[0]['wt_sequence']
    spacer = rows[0]['pegRNA_spacer']
    nick = wt1.index(spacer) + len(spacer) - 3
    poly_pos = nick + 2
    base_nt = rows[1]['wt_sequence'][poly_pos]
    alt_nt = 'C' if base_nt != 'C' else 'A'
    rows[1]['wt_sequence'] = rows[1]['wt_sequence'][:poly_pos] + alt_nt + rows[1]['wt_sequence'][poly_pos + 1:]
    rows[1]['prime_edited_sequence'] = rows[1]['prime_edited_sequence'][:poly_pos] + alt_nt + rows[1]['prime_edited_sequence'][poly_pos + 1:]
    write_csv(pe_opts['targets'], list(rows[0].keys()), rows)
    with pytest.raises(WorkflowError) as exc2:
        w.build_workflow_plan(**pe_opts, analysis_profile='standard')
    assert exc2.value.code == 'INVALID_OPTIONS'
    assert 'advanced' in str(exc2.value).lower()
    assert len(w.build_workflow_plan(**pe_opts, analysis_profile='advanced').targets) == 2


# ---------------------------------------------------------------------------
# 4. GUI Setup validation, recovery (options_from_plan), projection & Excel
# ---------------------------------------------------------------------------

def test_gui_setup_standard_and_advanced_profiles_and_recovery(tmp_path, monkeypatch):
    paths = pe_fixture(tmp_path / 'gui_inputs', samples=2, copies=2, reads=2)
    out_root = tmp_path / 'outputs'
    out_root.mkdir()
    refs = SetupReferences([paths['r1'], paths['r2']], output_roots=[out_root])
    samples = list(csv.DictReader(paths['samples'].open()))
    for s in samples:
        s['paired'] = False
    targets = [{k: v for k, v in row.items() if k in PETargetDraft.model_fields}
               for row in csv.DictReader(paths['targets'].open())]
    ids = list(refs.entries)
    store = DraftStore(refs)

    # 1. Legacy unspecified (None) matches explicit 'advanced' digests exactly.
    base_dict = dict(
        analysis_name='Profile study', r1=ids[0], r2=ids[1], samples=samples, targets=targets,
        analysis_mode='precise_edit', library_profile='custom', trim_r1='8', trim_r2='8',
        output_root=next(k for k, v in refs.entries.items() if v.kind == 'output_root'),
        workspace_name='ws_study',
    )
    d_none = store.create()
    d_none = store.patch(d_none.draft_id, DraftPatch(revision=0, content=DraftContent(**base_dict, analysis_profile=None)))
    v_none = store.validate(d_none.draft_id, d_none.revision)
    d_adv = store.create()
    d_adv = store.patch(d_adv.draft_id, DraftPatch(revision=0, content=DraftContent(**base_dict, analysis_profile='advanced')))
    v_adv = store.validate(d_adv.draft_id, d_adv.revision)
    assert v_none.status == 'VALID' and v_adv.status == 'VALID'
    assert v_none.preview.plan_identity_sha256 == v_adv.preview.plan_identity_sha256
    assert v_none.preview.scientific_identity_sha256 == v_adv.preview.scientific_identity_sha256
    assert v_none.preview.analysis_profile == 'advanced'

    # 2. Standard multi-copy PE is VALID with explicit scope warning and distinct plan/scientific identity.
    d_std = store.create()
    d_std = store.patch(d_std.draft_id, DraftPatch(revision=0, content=DraftContent(**base_dict, analysis_profile='standard')))
    v_std = store.validate(d_std.draft_id, d_std.revision)
    assert v_std.status == 'VALID'
    assert v_std.preview.analysis_profile == 'standard'
    assert v_std.preview.scientific_identity_sha256 != v_adv.preview.scientific_identity_sha256
    assert any(i.code == 'STANDARD_PROFILE_LIMITATION' and i.severity == 'WARNING' for i in v_std.issues)

    # 3. Multi-copy nuclease under Standard returns STANDARD_PROFILE_UNSUPPORTED on mode/analysis_profile without mutating draft.
    nuc_targets = [
        dict(analysis_mode='indel_nuclease', target_name='T1', copy_name='c1',
             wt_sequence=targets[0]['wt_sequence'], profile='explicit', quantification_window_coordinates='0-0'),
        dict(analysis_mode='indel_nuclease', target_name='T1', copy_name='c2',
             wt_sequence='C' + targets[0]['wt_sequence'][1:], profile='explicit', quantification_window_coordinates='0-0'),
    ]
    d_bad = store.create()
    d_bad = store.patch(d_bad.draft_id, DraftPatch(
        revision=0,
        content=DraftContent(**{**base_dict, 'analysis_mode': 'indel_nuclease', 'analysis_profile': 'standard', 'targets': nuc_targets}),
    ))
    v_bad = store.validate(d_bad.draft_id, d_bad.revision)
    assert v_bad.status == 'INVALID' and v_bad.preview is None
    assert any(i.code == 'STANDARD_PROFILE_UNSUPPORTED' and i.step == 'mode' and i.field == 'analysis_profile' for i in v_bad.issues)
    assert store.get(d_bad.draft_id).content.analysis_profile == 'standard'  # never silently switched!

    # 4. Standard workflow interrupted at report -> inspect_recovery + options_from_plan + w.resume_workflow -> viewer + Excel.
    from types import SimpleNamespace
    core = tmp_path / 'CRISPResso'
    core.write_text('#!/bin/sh\nprintf "CRISPResso 2.3.4\\n"\n')
    core.chmod(0o755)
    paths['crispresso'] = str(core)

    def offline_metrics(**kwargs):
        output = Path(kwargs.pop('output'))
        output.mkdir(parents=True)
        kwargs.pop('core')
        result = collect_metrics(**kwargs, comparator_root=output / 'comparator')
        (output / 'result.json').write_text(result.model_dump_json(indent=2) + '\n')
        (output / 'execution_failures.json').write_text('{}\n')
        return result

    monkeypatch.setattr(w, 'run_metrics', offline_metrics)
    real_report = w.generate_report
    with monkeypatch.context() as crash:
        crash.setattr(w, 'generate_report', lambda **k: (_ for _ in ()).throw(RuntimeError('simulated report crash')))
        with pytest.raises((RuntimeError, WorkflowError)):
            w.execute_workflow(**paths, analysis_profile='standard')
    monkeypatch.setattr(w, 'generate_report', real_report)

    plan = w.load(paths['output'] / 'workflow/plan.json', Plan)
    runtime = SimpleNamespace(crispresso=str(core), runtime_digest=plan.backend_identity.runtime_digest)
    inspected_plan, preflight, classification = inspect_recovery(paths['output'], runtime, check_active=False)
    assert classification in ('RESUMABLE', 'RESUMABLE_WITH_FORCE')
    force_args = ('report',) if classification == 'RESUMABLE_WITH_FORCE' else ()
    if force_args:
        inspected_plan, preflight, _ = inspect_recovery(paths['output'], runtime, force_args, check_active=False)
    recovered_opts = options_from_plan(inspected_plan, crispresso=str(core), runtime_digest=plan.backend_identity.runtime_digest)
    assert recovered_opts['analysis_profile'] == 'standard'
    w.resume_workflow(**recovered_opts, force=force_args, expected_plan=inspected_plan)
    w.verify_workflow_output(paths['output'])

    # Verify WorkspaceView and PEAnalyzer_Summary.xlsx record Standard profile cleanly.
    ws_store = WorkspaceStore([(None, paths['output'])])
    view = ws_store.open(ws_store.catalog()[0].registration_id)
    assert view.analysis_profile == 'standard'
    write_summary(paths['output'], view, plan)
    wb_path = paths['output'] / 'PEAnalyzer_Summary.xlsx'
    assert wb_path.exists()
    verify_summary(paths['output'], view, plan)
    wb = openpyxl.load_workbook(wb_path, data_only=True)
    defs = {row[0]: row[1] for row in wb['Definitions'].iter_rows(min_row=2, values_only=True) if row[0]}
    assert defs['Analysis profile'] == 'standard'


def test_standard_indel_pe_never_invokes_routing_trials(archive, monkeypatch):
    """Indel PE targets under Standard profile must never invoke routing.route_pair via geometry or evaluate_anchors."""
    import peanalyzer.routing as routing_mod
    from peanalyzer.backend.comparator import evaluate_anchors
    from peanalyzer.schemas import reverse_complement

    class NotCalled(BaseException):
        pass

    monkeypatch.setattr(routing_mod, 'route_pair', lambda *a, **k: (_ for _ in ()).throw(NotCalled('route_pair called')))

    base = panel()[0]
    wt = base.wt_sequence
    ins = 'GTGAGCGGCTGGCGGCTGTTCAAGAAGATTAGC'
    pe_seq = wt[:122] + ins + wt[122:]
    ext = reverse_complement(pe_seq[105:122 + len(ins) + 12])
    target = base.model_copy(update={
        'target_name': 'T_INS',
        'prime_edited_sequence': pe_seq,
        'pegRNA_extension': ext,
    })

    res, called = trace_peanalyzer_calls(lambda: collect(
        archive,
        targets=[target],
        analysis_profile='standard',
        routing_root=None,
        copy_roots=None,
        comparator_root=None,
    ))
    assert res.anchor_evidence['analysis_profile'] == 'standard'
    assert not (called & FORBIDDEN_STANDARD_CALLS)
    anchor_eval = evaluate_anchors([target], {})
    assert anchor_eval['metric'] == 'target_crispresso_native_pe'


