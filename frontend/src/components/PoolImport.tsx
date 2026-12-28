import { useState, useEffect } from 'react';
import { api, upload } from '../api/client';
import { message, submission } from '../api/projects';
import type { DraftContent, DraftView, DraftValidation, PlanPreview, SetupFile } from '../models/setup';
import { Table } from './Common';

type Pool = { id: string; rows: number[]; samples: DraftContent['samples'] };
type Excluded = { pool: string; target: string; row: number };
type Shared = { pool: string; barcodes: string[]; targets: string[]; rows: number[] };
type Sheet = {
  unmapped: string[];
  targets: string[];
  excluded: Excluded[];
  shared_barcodes: Shared[];
  sha256: string;
  headers: string[];
  sheets: string[];
  sheet: string;
  fields: string[];
  required: string[];
  errors: { row: number; field: string; message: string }[];
  pools: Pool[];
};
type Review = { draft: DraftView; plan: PlanPreview; warnings: string[] };
type Candidate = { name: string; source: File | SetupFile };
type Pair = { pool: Pool; r1: Candidate[]; r2: Candidate[] };
const suffix = /\.(fastq|fq)(\.gz)?$/i;
// Preserve repeated spaces visually. Always submit the original worksheet value.
function displayLabel(label: string) {
  return label.replace(/ {2,}/g, (spaces) => '\u00a0'.repeat(spaces.length));
}

export function matchPools(pools: Pool[], files: Candidate[], excluded: Excluded[] = []) {
  const excludedPools = new Set(excluded.map((r) => r.pool));
  const ignored: string[] = [];
  const pairs: Pair[] = pools.map((pool) => ({ pool, r1: [], r2: [] }));
  const errors: string[] = [];
  for (const file of files) {
    if (!suffix.test(file.name)) continue;
    const parsed = /^(.+)[_.-]R([12])(?:_\d{3})?$/.exec(file.name.replace(suffix, ''));
    const match = pairs.find((p) => p.pool.id === parsed?.[1]);
    if (parsed && !match && excludedPools.has(parsed[1])) ignored.push(file.name);
    else if (!parsed || !match) errors.push('Unmatched FASTQ · ' + file.name);
    else match[parsed[2] === '1' ? 'r1' : 'r2'].push(file);
  }
  for (const p of pairs) {
    if (p.r1.length !== 1 || p.r2.length !== 1) errors.push(p.pool.id + ' · expected one R1 and one R2');
    else if (p.r1[0].name.replace(/R1(?=(?:_\d{3})?\.(?:fastq|fq)(?:\.gz)?$)/i, 'R2') !== p.r2[0].name)
      errors.push(p.pool.id + ' · inconsistent pair suffixes');
  }
  return { pairs, errors, ignored };
}

export function PoolImport({
  project,
  content,
  registered,
  defaults,
}: {
  project: string;
  content: DraftContent;
  registered: SetupFile[];
  defaults: Record<string, string>;
}) {
  const [headerRow, setHeaderRow] = useState('1'),
    [worksheet, setWorksheet] = useState('');
  const [book, setBook] = useState<File | null>(null),
    [sheet, setSheet] = useState<Sheet | null>(null),
    [mapping, setMapping] = useState(defaults);
  const [files, setFiles] = useState<Candidate[]>([]),
    [reviews, setReviews] = useState<Review[]>([]),
    [busy, setBusy] = useState(false),
    [status, setStatus] = useState('');
  const [reviewKey, setReviewKey] = useState(''),
    [profile, setProfile] = useState('');
  const [target, setTarget] = useState('');
  const [checks, setChecks] = useState<Record<string, boolean>>({});
  const configured = content.targets[0]?.target_name || '';
  const mismatch = !!target && target !== configured;
  const confirmations = [
    ...(!mapping.target
      ? [['target', 'I confirm all rows in this sheet belong to ' + displayLabel(configured) + '.']]
      : []),
    ...(!mapping.sample_role ? [['role', 'Treat all samples as experimental.']] : []),
    ...(mismatch
      ? [['alias', 'I confirm the worksheet and configured names refer to the same target.']]
      : []),
    ...(sheet?.shared_barcodes.length
      ? [['shared', 'I have independently checked that these amplicons are not similar.']]
      : []),
  ];
  const targetSettings = JSON.stringify(content.targets);
  useEffect(() => {
    setChecks({});
    setReviews([]);
  }, [targetSettings, content.library_profile]);
  const key = JSON.stringify([
    content,
    project,
    sheet?.sha256,
    sheet?.sheet,
    headerRow,
    mapping,
    target,
    checks,
  ]);
  const unmapped = sheet?.headers.filter((h) => !Object.values(mapping).includes(h)) || [];
  // Escape punctuation and non-ASCII labels without changing the selected target.
  function destination(pool: string) {
    const suffix = (target || configured).replace(
      /[^a-zA-Z0-9.-]/gu,
      (c) => '_' + c.codePointAt(0)!.toString(16) + '_',
    );
    return content.workspace_name + '_' + pool + '_' + suffix;
  }
  const { pairs, errors, ignored } = matchPools(sheet?.pools || [], files, sheet?.excluded);
  const valid =
    !!sheet?.pools.length &&
    !errors.length &&
    content.library_profile === profile &&
    !!configured &&
    (!mapping.target || !!target) &&
    confirmations.every(([id]) => checks[id]);
  async function work(fn: () => Promise<void>) {
    setBusy(true);
    setStatus('');
    try {
      await fn();
    } catch (e) {
      setStatus(message(e));
    } finally {
      setBusy(false);
    }
  }
  async function read(file: File, name = '', columns?: Record<string, string>, selection = '') {
    setTarget('');
    setChecks({});
    setReviews([]);
    setSheet(null);
    setWorksheet(name);
    const path =
      'projects/sheet?' +
      new URLSearchParams({
        name,
        header_row: headerRow,
        target: selection,
        profile: content.library_profile,
        mapping: JSON.stringify(columns || {}),
      });
    const data = await upload<Sheet>(
      path,
      file,
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    );
    if (columns && sheet?.sha256 !== data.sha256)
      throw Error('The selected workbook changed. Choose it again.');
    setSheet(data);
    if (columns) setTarget(selection || (data.targets.length === 1 ? data.targets[0] : ''));
    setWorksheet(data.sheet);
    setProfile(content.library_profile);
    if (!columns) {
      const selected: Record<string, string> = {};
      for (const k of data.fields) {
        const value = defaults[k] || (k === 'target' ? '' : k);
        if (data.headers.includes(value)) selected[k] = value;
      }
      setMapping(selected);
    } else if (!data.errors.length) await api('projects/mapping', { project, mapping });
  }
  async function input(candidate: Candidate) {
    const file = candidate.source;
    if ('file_id' in file) return file.file_id;
    return (
      await upload<SetupFile>(
        'setup/uploads/fastq?filename=' + encodeURIComponent(file.name),
        file,
        'application/octet-stream',
      )
    ).file_id;
  }
  async function preview() {
    setReviews([]);
    const items: Review[] = [];
    for (const pair of pairs) {
      const id = pair.pool.id;
      setStatus('Checking ' + id + '…');
      const r1 = await input(pair.r1[0]),
        r2 = await input(pair.r2[0]);
      const next: DraftContent = {
        ...content,
        input_mode: 'run',
        demux: null,
        analysis_name: content.analysis_name + ' ' + id + ' ' + (target || configured),
        workspace_name: destination(id),
        samples: pair.pool.samples,
        r1,
        r2,
      };
      const created = await api<DraftView>('drafts', {});
      const draft = await api<DraftView>(
        'drafts/' + created.draft_id,
        { revision: 0, content: next },
        'PATCH',
      );
      const check = await api<DraftValidation>('drafts/' + draft.draft_id + '/validate', {
        revision: draft.revision,
      });
      if (check.status !== 'VALID') throw Error(id + ' · ' + check.issues.map((i) => i.message).join(' · '));
      const plan = await api<PlanPreview>('drafts/' + draft.draft_id + '/preview?revision=' + draft.revision);
      items.push({ draft, plan, warnings: check.issues.map((i) => i.message) });
    }
    setReviews(items);
    setReviewKey(key);
    setStatus('Review all outputs, samples and settings before queueing.');
  }
  return (
    <details>
      <summary>Match an Excel worksheet to FASTQ pools</summary>
      <p>
        Use one target configuration per batch. Set the mode, target, library profile, analysis name and
        output prefix in this draft first. Match exact text pool IDs to ID_R1.fastq.gz and ID_R2.fastq.gz. One
        pool can contain several targets. Map the target column explicitly and review one target per batch.
      </p>
      {!project && <p>Enter a project name first.</p>}
      <fieldset disabled={busy || !project}>
        <legend>Read-only workbook · plain XLSX</legend>
        <label>
          Workbook
          <input
            type="file"
            accept=".xlsx"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) {
                setBook(f);
                void work(() => read(f));
              }
            }}
          />
        </label>
        <label>
          Header row
          <input
            type="number"
            min={1}
            max={50}
            value={headerRow}
            onChange={(e) => {
              setHeaderRow(e.target.value);
              setSheet(null);
              setReviews([]);
            }}
          />
        </label>
        {!sheet && book && (
          <>
            <label>
              Worksheet name (blank for active sheet)
              <input value={worksheet} onChange={(e) => setWorksheet(e.target.value)} />
            </label>
            <button onClick={() => work(() => read(book, worksheet))}>Read headers</button>
          </>
        )}
        {sheet && book && (
          <>
            <label>
              Worksheet
              <select value={sheet.sheet} onChange={(e) => work(() => read(book, e.target.value))}>
                {sheet.sheets.map((s) => (
                  <option key={s} value={s}>
                    {displayLabel(s)}
                  </option>
                ))}
              </select>
            </label>
            <div className="project-grid">
              {sheet.fields.map((k) => (
                <label key={k}>
                  {k}
                  {sheet.required.includes(k) ? ' *' : ''}
                  <select
                    value={mapping[k] || ''}
                    onChange={(e) => {
                      const m = { ...mapping };
                      if (e.target.value) m[k] = e.target.value;
                      else delete m[k];
                      setMapping(m);
                      setReviews([]);
                      setTarget('');
                      setChecks({});
                      setSheet({
                        ...sheet,
                        pools: [],
                        targets: [],
                        excluded: [],
                        shared_barcodes: [],
                        errors: [],
                      });
                    }}
                  >
                    <option value="">Unmapped</option>
                    {sheet.headers.map((h) => (
                      <option key={h} value={h}>
                        {displayLabel(h)}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </div>
            <p>Unmapped columns · {unmapped.length ? unmapped.map(displayLabel).join(' · ') : 'None'}</p>
            <p>Workbook SHA-256 · {sheet.sha256}</p>
            <button
              disabled={sheet.required.some((k) => !mapping[k])}
              onClick={() => work(() => read(book, sheet.sheet, mapping))}
            >
              Validate &amp; save mapping
            </button>
            {sheet.targets.length > 1 && (
              <label>
                Batch target
                <select
                  value={target}
                  onChange={(e) => work(() => read(book, sheet.sheet, mapping, e.target.value))}
                >
                  <option value="">Choose an exact worksheet target</option>
                  {sheet.targets.map((t) => (
                    <option key={t} value={t}>
                      {displayLabel(t)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {sheet.errors.map((r, i) => (
              <p key={i} role="alert">
                Row {r.row} · {r.field} · {r.message}
              </p>
            ))}
          </>
        )}
      </fieldset>
      {!!sheet?.pools.length && (
        <fieldset disabled={busy}>
          <legend>Review this batch</legend>
          <p>
            Worksheet target · <strong>{displayLabel(target) || 'Unmapped'}</strong> / Configured target ·{' '}
            <strong>{displayLabel(configured) || 'Missing'}</strong>
          </p>
          {!!sheet.excluded.length && (
            <Table caption="Excluded worksheet rows" headers={['Pool', 'Target', 'Excel row']}>
              {sheet.excluded.map((r) => (
                <tr key={r.row}>
                  <td>{r.pool}</td>
                  <td>{displayLabel(r.target)}</td>
                  <td>{r.row}</td>
                </tr>
              ))}
            </Table>
          )}
          {!!sheet.shared_barcodes.length && (
            <>
              <p role="alert" className="field-issues">
                Shared barcode risk. Reads from similar amplicons can be counted together even with a passing
                QC result. Confirmation does not guarantee accuracy. Do not proceed if similarity is unknown.
              </p>
              <Table
                caption="Shared barcodes across targets"
                headers={['Pool', 'Barcode IDs', 'Targets', 'Excel rows']}
              >
                {sheet.shared_barcodes.map((r) => (
                  <tr key={r.rows.join(',')}>
                    <td>{r.pool}</td>
                    <td>{r.barcodes.join(', ')}</td>
                    <td>{r.targets.map(displayLabel).join(', ')}</td>
                    <td>{r.rows.join(', ')}</td>
                  </tr>
                ))}
              </Table>
            </>
          )}
          {confirmations.map(([id, label]) => (
            <label key={id}>
              <input
                type="checkbox"
                checked={!!checks[id]}
                onChange={(e) => {
                  setReviews([]);
                  setStatus('');
                  setChecks({ ...checks, [id]: e.target.checked });
                }}
              />
              {label}
            </label>
          ))}
          <label>
            FASTQ folder
            <input
              type="file"
              multiple
              {...{ webkitdirectory: '' }}
              onChange={(e) => {
                setReviews([]);
                setFiles(Array.from(e.target.files || []).map((source) => ({ name: source.name, source })));
              }}
            />
          </label>
          <button
            onClick={() => {
              setReviews([]);
              setFiles(
                registered
                  .filter((f) => f.kind === 'fastq' && f.origin === 'launcher')
                  .map((source) => ({ source, name: source.label })),
              );
            }}
          >
            Use launcher files
          </button>
          {ignored.length > 0 && <p>Ignored FASTQ files from excluded pools · {ignored.join(', ')}</p>}
          <Table
            caption="Exact matches"
            headers={['Pool', 'Excel rows', 'Sample IDs', 'R1', 'R2', 'Configured target', 'Output name']}
          >
            {pairs.map((p) => (
              <tr key={p.pool.id}>
                <td>{p.pool.id}</td>
                <td>{p.pool.rows.join(', ')}</td>
                <td>{p.pool.samples.map((s) => s.barcode_id).join(', ')}</td>
                <td>{p.r1.map((f) => f.name).join(', ') || 'Missing'}</td>
                <td>{p.r2.map((f) => f.name).join(', ') || 'Missing'}</td>
                <td>{displayLabel(configured) || 'Missing'}</td>
                <td>{destination(p.pool.id)}</td>
              </tr>
            ))}
          </Table>
          {errors.map((m, i) => (
            <p key={i} className="field-issues">
              {m}
            </p>
          ))}
          {profile !== content.library_profile && <p>Revalidate this mapping for the changed profile.</p>}
          <button
            disabled={
              !valid ||
              !content.output_root ||
              !content.workspace_name ||
              !content.targets.length ||
              !content.analysis_name
            }
            onClick={() => work(preview)}
          >
            Upload and validate all pools
          </button>
          <p>Uploads are retained locally even if validation fails. No analysis starts here.</p>
          {reviews.length > 0 && key === reviewKey && valid && (
            <>
              {reviews.map((r) => (
                <details key={r.draft.draft_id}>
                  <summary>
                    {r.plan.output_proposal} · {r.plan.target_name} · {r.plan.sample_count} samples ·{' '}
                    {r.warnings.length} warnings
                  </summary>
                  {r.warnings.map((w, i) => (
                    <p key={i}>{w}</p>
                  ))}
                  <pre>{JSON.stringify(r.plan, null, 2)}</pre>
                </details>
              ))}
              <button
                className="primary"
                onClick={() =>
                  work(async () => {
                    await api('projects/queue', {
                      project,
                      jobs: reviews.map((r) => submission(r.draft, r.plan)),
                    });
                    setReviews([]);
                    setStatus('All reviewed pools added. Open Projects & queue to start.');
                  })
                }
              >
                Queue all reviewed pools
              </button>
            </>
          )}
        </fieldset>
      )}
      <p role="status">{status}</p>
    </details>
  );
}
