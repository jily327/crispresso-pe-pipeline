"""Presentation-only XLSX projection of verified target-primary observations."""
import csv
from datetime import datetime, timezone
import stat
import os
from pathlib import Path
import tempfile
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from peanalyzer import __version__
from peanalyzer.gui.scientific_workbook import WorkbookMismatch, scientific_sheets, verify_table, write_table
from peanalyzer.gui.summary_tables import EXACT_LABEL, PE_HEADERS, PE_LABEL, SUPPLEMENT

FILENAME = 'PEAnalyzer_Summary.xlsx'
JADE = 'JADE_Summary.xlsx'


def filename(plan):
    return JADE if 'jade' in getattr(plan,'normalized_options',{}) else FILENAME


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
    from .jade_tables import projection
    path = no_symlinks(Path(root) / filename(plan))
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('Expected a regular workbook')
    book = load_workbook(path, read_only=True, data_only=False)
    try:
        if 'Summary' in book.sheetnames and list(next(book['Summary'].values, ())) != LEGACY_HEADERS:
            # Original GUI order may differ from the canonical stored CSV. Bind every
            # row to its barcode and verify the complete inventory and all values.
            if 'Definitions' not in book.sheetnames:
                raise WorkbookMismatch('Definitions sheet is missing')
            order = [r[1] if len(r)>1 else None for r in list(book['Summary'].values)[1:]]
            gui = book['Definitions']['B8'].value == GUI_ORDER
            if gui and (len(order)!=len(plan.samples) or set(order)!={s['barcode_id'] for s in plan.samples}):
                raise WorkbookMismatch('Summary sample identities differ')
            samples = ordered_samples(plan, order if gui else None)
            # RC2 did not include a separate failure row. Only accept its exact
            # older projection for workspaces produced by an earlier build.
            from .measurement_catalog import completion_notice
            legacy = False
            if completion_notice(view) and book['Definitions']['B2'].value == 'Native-first Summary v2':
                from peanalyzer.workflow import software_identity
                legacy = plan.software_identity.package_code_sha256 != software_identity().package_code_sha256
            expected = projection(view, plan, samples, definitions(view, plan, gui), legacy_notices=legacy)
            if book.sheetnames != list(expected):
                raise WorkbookMismatch('Unexpected workbook sheets')
            for name, (rows, percentages) in expected.items():
                verify_table(book[name], rows, percentages, precise_display=True)
            return

        if filename(plan)==JADE:
            raise WorkbookMismatch('JADE Summary is missing or has legacy columns')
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
    destination = Path(root) / filename(plan)
    if destination.exists() or destination.is_symlink():
        raise ValueError('Summary destination already exists; refusing to overwrite')
    samples = ordered_samples(plan, sample_order)
    workbook = Workbook()
    workbook.remove(workbook.active)
    from .jade_tables import projection, COLORS
    for name, (rows, percentages) in projection(view, plan, samples, definitions(view, plan, sample_order is not None)).items():
        write_table(workbook, name, rows, percentages, precise_display=True)
        sheet = workbook[name]
        if filename(plan)==JADE:
            from openpyxl.formatting.rule import CellIsRule
            sheet.sheet_view.showGridLines = False
            sheet.sheet_properties.pageSetUpPr.fitToPage = True
            sheet.row_dimensions[1].height = 38
            for cell in sheet[1]:
                cell.font = Font(bold=True, color='FFFFFF')
                cell.fill = PatternFill('solid',fgColor='145A46')
                cell.alignment = Alignment(wrap_text=True,vertical='center')
                if cell.value=='Status' and sheet.max_row>1:
                    for label, color in COLORS.items():
                        letter = cell.column_letter
                        sheet.conditional_formatting.add(f'{letter}2:{letter}{sheet.max_row}',
                            CellIsRule(operator='equal',formula=['"'+label+'"'],fill=PatternFill('solid',fgColor=color)))
            if name=='Summary':
                for i in range(1,10):
                    sheet.column_dimensions[get_column_letter(i)].width = 16 if i!=7 else 24
                sheet.row_dimensions[1].height = 55
                from openpyxl.worksheet.hyperlink import Hyperlink
                for cell in sheet['K'][1:]:
                    if cell.value:
                        target = 'CRISPResso' if 'Individual observations available' in str(cell.value) else 'QC'
                        cell.hyperlink = Hyperlink(ref=cell.coordinate,location=f"'{target}'!A1",tooltip=f"Open {target}")
                        cell.font = Font(color='145A46',underline='single')
                        sheet.row_dimensions[cell.row].height = min(180, 22*(1+len(str(cell.value))//34))
            if name=='Parameters':
                sheet.column_dimensions['A'].width=54
                sheet.column_dimensions['B'].width=95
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
                cell.fill = PatternFill('solid', fgColor='145A46' if filename(plan)==JADE else '245CA6')
                cell.alignment = Alignment(wrap_text=True, vertical='center')
            sheet.row_dimensions[1].height = 55 if filename(plan)==JADE else 34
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


def _identity(path):
    from peanalyzer.workflow_storage import no_symlinks, sha
    info = no_symlinks(path).lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('Expected a regular workbook')
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size, sha(path)


def _archive(path):
    # Exclusive creation preserves existing archives even within the same second.
    timestamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    index = 0
    while True:
        suffix = f'-{index}' if index else ''
        archive = path.with_name(f'{path.stem}.superseded-{timestamp}{suffix}.xlsx')
        try:
            os.link(path, archive, follow_symlinks=False)
            return archive
        except FileExistsError:
            index += 1


def ensure_summary(root, view, plan, *, after_run=False, sample_order=None):
    """Return True only for an export generated and verified on this call."""
    from peanalyzer.workflow_storage import no_symlinks
    path = no_symlinks(Path(root)/filename(plan))
    previous = None
    if path.exists():
        previous = _identity(path)
        try:
            verify_summary(root, view, plan)
        except WorkbookMismatch:
            if not after_run or path.name != JADE:
                raise
        else:
            if previous != _identity(path):
                raise ValueError('Workbook changed while being verified')
            return False

    def check_unlocked():
        if no_symlinks(path.with_name('~$'+path.name)).exists():
            raise PermissionError('Close the workbook in Excel and retry')

    check_unlocked()
    # Generate and verify before touching the previous export. Both links and
    # the final rename stay on this volume. Never unlink the original on error.
    with tempfile.TemporaryDirectory(dir=root, prefix='.jade-export-') as tmp:
        stage = Path(tmp)
        write_summary(stage, view, plan, sample_order=sample_order)
        verify_summary(stage, view, plan)
        staged = stage/path.name
        check_unlocked()
        if previous is None:
            os.link(staged, path, follow_symlinks=False)
        else:
            if previous != _identity(path):
                raise ValueError('Workbook changed during export')
            archived = _archive(path)
            if previous != _identity(archived) or previous != _identity(path):
                raise ValueError('Workbook changed during archival')
            check_unlocked()
            os.replace(staged, path)
    verify_summary(root, view, plan)
    return True


def export_completed(root, *, after_run=False, completion=None):
    from .workspace import WorkspaceStore
    from peanalyzer.workflow_models import Plan
    from peanalyzer.workflow_storage import load, owned
    root = Path(root)
    store = WorkspaceStore([(None,root)])
    view = store.open(store.catalog()[0].registration_id, publish=False)
    plan = load(owned(root,'workflow/plan.json'),Plan)
    if completion is not None:
        from .measurement_catalog import completion_notice
        notice = completion_notice(view)
        if notice:
            completion['partial_backend_failures'] = notice.model_dump()
    ensure_summary(root, view, plan, after_run=after_run)
    return filename(plan)


def record_export(root, reporting):
    """Independent presentation receipt. Never mutate the scientific manifest."""
    from peanalyzer.workflow_storage import atomic_json, owned, sha
    import warnings
    try:
        record = dict(reporting, workflow_manifest_sha256=sha(owned(root,'workflow_manifest.json')))
        if reporting.get('status')=='PASS':
            record['workbook_sha256']=sha(owned(root, JADE))
        atomic_json(owned(root, 'jade-reporting.json'),record)
    except (OSError,ValueError) as exc:
        warnings.warn(f'Cannot write Excel status: {exc}')
