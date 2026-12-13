"""Presentation-only XLSX projection of verified target-primary observations."""
import csv
import os
from pathlib import Path
import tempfile
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from peanalyzer import __version__
from peanalyzer.gui.scientific_workbook import scientific_sheets, verify_table, write_table
from peanalyzer.gui.summary_tables import EXACT_LABEL, PE_HEADERS, PE_LABEL, SUPPLEMENT, tables

FILENAME = 'PEAnalyzer_Summary.xlsx'
HEADERS = PE_HEADERS
LEGACY_HEADERS = ['Sample name', 'Barcode', 'CRISPResso edit %', 'CRISPResso reads/reads',
           'Precise edit %', 'Precise reads/reads']
METRICS = ('target_crispresso_native_pe', 'total_precise_pe')


def literal(cell, value):
    """Preserve names and arbitrary-size count strings without Excel formulas."""
    cell.value = str(value)
    cell.data_type = 's'


def ordered_samples(plan, sample_order=None):
    """Use accepted GUI order, verified CSV order, or deterministic barcode order."""
    from peanalyzer.workflow_storage import no_symlinks, sha
    samples = {s['barcode_id']: s for s in plan.samples}
    if sample_order is not None:
        if len(sample_order)!=len(samples) or set(sample_order)!=set(samples):
            raise ValueError('Accepted sample order does not match verified sample identities')
        return [samples[key] for key in sample_order]
    source = getattr(plan, 'inputs', {}).get('samples')
    if source is not None:
        path = no_symlinks(Path(source.source_path))
        if sha(path) != source.sha256:
            raise ValueError('Sample source changed before export')
        with path.open(newline='', encoding='utf-8-sig') as stream:
            ids = [row['barcode_id'].strip() for row in csv.DictReader(stream)]
        if sha(path) != source.sha256 or len(ids) != len(samples) or set(ids) != set(samples):
            raise ValueError('Sample source order does not match the verified plan')
        return [samples[key] for key in ids]
    return sorted(plan.samples, key=lambda sample: sample['barcode_id'])


def _biological_samples(plan, sample_order=None):
    from peanalyzer.schemas import biological_role
    return [s for s in ordered_samples(plan, sample_order)
            if biological_role(s.get('sample_role', 'experimental'))]


def verify_summary(root, view, plan):
    """An existing presentation file must agree with the newly verified values."""
    from openpyxl import load_workbook
    from math import isclose
    from peanalyzer.workflow_storage import no_symlinks
    path = no_symlinks(Path(root) / FILENAME)
    book = load_workbook(path, read_only=True, data_only=False)
    try:
        if 'Summary' in book.sheetnames and list(next(book['Summary'].values)) != LEGACY_HEADERS:
            # Original GUI order may differ from the canonical stored CSV. Bind every
            # row to its barcode and verify the complete inventory and all values.
            order = [r[1] for r in list(book['Summary'].values)[1:]]
            gui = book['Definitions']['B8'].value == GUI_ORDER
            samples = ordered_samples(plan, order if gui else None)
            expected = tables(view, samples, definitions(view, plan, gui))
            if book.sheetnames != list(expected):
                raise ValueError('Unexpected workbook sheets')
            for name, (rows, percentages) in expected.items():
                verify_table(book[name], rows, percentages, precise_display=True)
            return

        # Historical v1.1.0 exports retain their original counts-only Summary contract.
        sheets = scientific_sheets(view)
        expected = (['Summary', 'Definitions'] if view.mode == 'precise_edit' else []) + list(sheets)
        if book.sheetnames != expected:
            raise ValueError('Existing summary has unexpected sheets')
        for name, (table, percentages) in sheets.items():
            verify_table(book[name], table, percentages)
        if view.mode == 'indel_nuclease':
            return
        rows = list(book['Summary'].iter_rows())
        samples = _biological_samples(plan)
        if len(rows) != len(samples) + 1 or [c.value for c in rows[0]] != LEGACY_HEADERS:
            raise ValueError('Existing summary has an unexpected row inventory')
        by_id={s['barcode_id']:s for s in samples}
        if len(rows[1:])!=len({row[1].value for row in rows[1:]}):
            raise ValueError('Duplicate summary sample')
        for row in rows[1:]:
            sample=by_id.get(row[1].value)
            if sample is None or any(cell.data_type=='f' for cell in row):
                raise ValueError('Unknown sample or formula in summary')
            if [c.value for c in row[:2]] != [sample['sample_name'], sample['barcode_id']]:
                raise ValueError('Existing summary sample identity differs')
            for metric, column in zip(METRICS, (2, 4)):
                matches = [o for o in view.observations if o.sample_id == sample['barcode_id']
                    and o.metric_name == metric and o.copy_name is None and not o.routing_conditioned]
                value = matches[0] if len(matches) == 1 else None
                if value is None or value.status != 'REPORTABLE' or value.fraction is None:
                    valid = row[column].value == row[column + 1].value == 'Not available'
                else:
                    valid = (row[column].data_type == 'n' and isinstance(row[column].value, (int, float))
                        and isclose(row[column].value, value.fraction, rel_tol=1e-14, abs_tol=1e-15)
                        and row[column + 1].data_type == 's'
                        and row[column + 1].value == f'{value.numerator} / {value.denominator}')
                if not valid:
                    raise ValueError('Existing summary differs from authoritative target metrics')
    finally:
        book.close()


GUI_ORDER = 'Accepted GUI input order, checked against verified sample identities.'
CSV_ORDER = 'Verified sample CSV order or deterministic barcode order.'


def definitions(view, plan, gui):
    pe = view.mode == 'precise_edit'
    sources = sorted({o.source.name + ' SHA-256 ' + o.source.sha256 for o in view.observations})
    rows = [
        ('PEAnalyzer version', getattr(getattr(plan, 'software_identity', None), 'pipeline_version', __version__)),
        ('Workbook format', 'Native-first Summary v2'),
        ('Analysis mode', view.mode),
        ('Target', view.targets[0]),
        (PE_LABEL, 'Prime-edited reference assignments / native aligned reads. NOT Modified% or proof of an exact product.')
        if pe else ('Indel %', 'Insertion or deletion within the selected window / assessable aligned reads. Substitution alone does not count.'),
        (EXACT_LABEL, 'Supplementary only. Exact PE / (exact WT + exact PE) from independent prepared read pairs. See Independent measurements.')
        if pe else ('Overlap', 'Insertion-containing and deletion-containing categories overlap. Do not add. Windows are zero-based and inclusive.'),
        ('Source metric identifiers', ', '.join(METRICS) if pe else 'indel_fraction'),
        ('Ordering', GUI_ORDER if gui else CSV_ORDER),
        ('Analysis profile', getattr(view, 'analysis_profile', 'advanced')),
        ('Scope', 'Whole-target observations only. Copy-conditioned values remain in the detailed sheets.'),
        ('Missing values', 'Blank percentages indicate unavailable values. Only measured zeros display 0.00%. See Status and QC.'),
        ('Runtime', 'Runtime evidence is separate from measurement eligibility. Review unqualified observations in Original CRISPResso2.'),
        ('Runtime identity limitation', 'A declared digest alone does not attest the image that ran.'),
        ('Declared qualified runtime', plan.backend_identity.runtime_digest if hasattr(plan, 'backend_identity') else 'Not recorded'),
        ('Controls', 'QC-only rows are excluded from biological summaries. Biological control grouping depends on editor, treatment and dpi.'),
        ('Verified source snapshot', view.snapshot_id),
        ('Workspace', Path(plan.output).name if hasattr(plan, 'output') else 'Not recorded'),
    ]
    if pe:
        rows.append(('Eligible / prepared', 'Exact denominator / prepared pairs for the same population. Check coverage before interpreting a selected subset.'))
    return rows + [('Metric source', source) for source in sources]


def write_summary(root, view, plan, *, sample_order=None):
    """Publish one workbook exclusively for a new, verified, single-target workspace."""
    if len(view.targets) != 1:
        raise ValueError('The desktop summary requires one target')
    destination = Path(root) / FILENAME
    if destination.exists() or destination.is_symlink():
        raise ValueError('Summary destination already exists; refusing to overwrite')
    samples = ordered_samples(plan, sample_order)
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, (rows, percentages) in tables(view, samples, definitions(view, plan, sample_order is not None)).items():
        write_table(workbook, name, rows, percentages, precise_display=True)
        sheet = workbook[name]
        if name == 'Definitions':
            sheet.column_dimensions['A'].width = 40
            sheet.column_dimensions['B'].width = 115
            sheet.auto_filter.ref = None
            sheet.freeze_panes = None
            for cell in sheet['B']:
                cell.alignment = Alignment(wrap_text=True)
        if name in ('Summary', SUPPLEMENT):
            for cell in sheet[1]:
                cell.font = Font(bold=True, color='FFFFFF')
                cell.fill = PatternFill('solid', fgColor='245CA6')
                cell.alignment = Alignment(wrap_text=True, vertical='center')
            sheet.row_dimensions[1].height = 34
            for i, label in enumerate(rows[0], 1):
                if label in ('QC and eligibility', 'Reasons', 'Interpretation', 'Overlapping categories'):
                    sheet.column_dimensions[get_column_letter(i)].width = 46
                    for cell in sheet[get_column_letter(i)][1:]:
                        cell.alignment = Alignment(wrap_text=True, vertical='center')
    fd, temporary = tempfile.mkstemp(prefix='.peanalyzer-summary-', suffix='.xlsx', dir=root)
    try:
        with os.fdopen(fd, 'wb') as stream:
            workbook.save(stream)
            stream.flush()
            os.fsync(stream.fileno())
        # Exclusive atomic publication; never overwrite an unrelated file.
        os.link(temporary, destination, follow_symlinks=False)
    finally:
        Path(temporary).unlink(missing_ok=True)
        workbook.close()
