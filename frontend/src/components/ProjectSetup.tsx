import { fingerprint, Source, useReferenceWatch } from './ReferenceWatch';
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { display, Library, message, projectName, remember, submission, Template } from '../api/projects';
import type { DraftContent, DraftView, PlanPreview, SetupFile } from '../models/setup';
import { Fields } from './Common';
import { PoolImport } from './PoolImport';

type Props = {
  content: DraftContent;
  draft: DraftView;
  plan: PlanPreview | null;
  edit: (content: DraftContent) => void;
  files: SetupFile[];
  disabled: boolean;
  blockRun: (blocked: boolean) => void;
};
export function ProjectSetup({ content, draft, plan, edit, files, disabled, blockRun }: Props) {
  const [library, setLibrary] = useState<Library | null>(null),
    [project, setProject] = useState(projectName);
  const [template, setTemplate] = useState<Template | null>(null),
    [name, setName] = useState(''),
    [notes, setNotes] = useState('');
  const [source, setSource] = useState<Source>({
    source: '',
    source_hash: '',
  });
  const picker = (window as Window & { showOpenFilePicker?: () => Promise<FileSystemFileHandle[]> })
    .showOpenFilePicker;
  const failed = useReferenceWatch(source);
  const mismatch = !!(
    template?.source_hash &&
    source.source_hash &&
    template.source_hash !== source.source_hash
  );
  const blocked = failed || mismatch;
  useEffect(() => blockRun(blocked), [blocked, blockRun]);
  const [query, setQuery] = useState(''),
    [favorite, setFavorite] = useState(
      () => new Set<string>(JSON.parse(sessionStorage.getItem('jade-stars') || '[]')),
    );
  const [status, setStatus] = useState(''),
    [busy, setBusy] = useState(false),
    [diag, setDiag] = useState<Record<string, unknown> | null>(null);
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
  async function refresh() {
    setLibrary(await api<Library>('projects/library'));
  }
  const options =
    library?.templates
      .filter(
        (t) =>
          t.project === project &&
          [t.name, t.notes, t.content.targets[0]?.target_name]
            .join(' ')
            .toLowerCase()
            .includes(query.toLowerCase()),
      )
      .sort((a, b) => Number(favorite.has(b.checksum)) - Number(favorite.has(a.checksum))) || [];
  const names = Array.from(
    new Set([...(library?.templates || []), ...(library?.runs || [])].map((r) => r.project)),
  );
  function load(copy: boolean) {
    if (!template) return;
    edit({
      ...template.content,
      samples: copy ? template.content.samples : content.samples,
      analysis_name: content.analysis_name,
      r1: null,
      r2: null,
      demux: null,
      output_root: content.output_root,
      workspace_name: '',
    });
    setStatus('Loaded settings. Select inputs and a new output, then validate again.');
  }
  return (
    <>
      {blocked && (
        <p role="alert">
          Reference source changed, differs from the selected version or cannot be read. Recheck the file and
          review the target before running.
        </p>
      )}
      <details
        className="project-tools"
        onToggle={(e) => {
          if (e.currentTarget.open && !library) void work(refresh);
        }}
      >
        <summary>Project setup · references, Excel matching &amp; system check</summary>
        <fieldset disabled={disabled || busy}>
          <legend>Local project</legend>
          <label>
            Project name
            <input
              list="project-names"
              value={project}
              onChange={(e) => {
                const p = e.target.value;
                setProject(p);
                remember(p);
                setTemplate(null);
                setStatus('');
                setSource({ source: '', source_hash: '' });
                setName('');
                setNotes('');
              }}
            />
          </label>
          <datalist id="project-names">
            {names.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </datalist>
          {plan && (
            <button
              disabled={!project || blocked}
              onClick={() =>
                work(async () => {
                  await api('projects/queue', { project, jobs: [submission(draft, plan)] });
                  setStatus('Added to Projects & queue. Start the queue there.');
                })
              }
            >
              Queue reviewed analysis
            </button>
          )}
          <button onClick={() => work(async () => setDiag(await api('projects/diagnostics', content)))}>
            Check system
          </button>
          {diag && (
            <>
              <Fields
                caption="Current runtime · availability only"
                values={Object.entries(diag).map(([name, value]) => ({ name, value: display(value) }))}
              />
              <p>
                Download cloud-only files first. Full input and runtime validation remain required. Available
                disk space is measured before output generation.
              </p>
            </>
          )}
          <label>
            Worker preset
            <select
              value={content.workers}
              onChange={(e) =>
                edit({ ...content, workers: Number(e.target.value) as DraftContent['workers'] })
              }
            >
              <option value={1}>Background · 1</option>
              <option value={2}>Balanced · 2</option>
              <option value={4}>Performance · 4</option>
              <option value={8}>Custom · 8</option>
            </select>
          </label>
          <details>
            <summary>Reference library &amp; versioned settings</summary>
            <p>
              Saved versions include the sample sheet and target fields. No input paths or destinations are
              copied. Review each reference before use.
            </p>
            <label>
              Find a reference
              <input
                type="search"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setTemplate(null);
                }}
              />
            </label>
            <label>
              Saved version
              <select
                value={template ? String(options.indexOf(template)) : ''}
                onChange={(e) => {
                  const t = options[Number(e.target.value)];
                  setTemplate(e.target.value ? t : null);
                  setSource({ source: '', source_hash: '' });
                  if (t) {
                    setName(t.name);
                    setNotes(t.notes);
                  }
                }}
              >
                <option value="">Choose explicitly</option>
                {options.map((t, i) => (
                  <option key={i} value={i}>
                    {favorite.has(t.checksum) ? '★ ' : ''}
                    {t.name} · v{t.version} · {t.content.targets[0]?.target_name}
                  </option>
                ))}
              </select>
            </label>
            {template && (
              <>
                <button
                  onClick={() => {
                    const changed = new Set(favorite);
                    if (changed.has(template.checksum)) changed.delete(template.checksum);
                    else changed.add(template.checksum);
                    setFavorite(changed);
                    sessionStorage.setItem('jade-stars', JSON.stringify([...changed]));
                  }}
                >
                  {favorite.has(template.checksum) ? 'Unstar' : 'Star for this session'}
                </button>
                <p>Reference SHA-256 · {template.reference}</p>
                <p>
                  {template.notes} · {template.source} {template.source_hash}
                </p>
                {source.source_hash &&
                  template.source_hash &&
                  template.source_hash !== source.source_hash && (
                    <p role="alert">Source file differs from the saved version. Check every target.</p>
                  )}
                <details>
                  <summary>Changes from this draft</summary>
                  {(Object.keys(template.content) as (keyof DraftContent)[])
                    .filter((k) => JSON.stringify(template.content[k]) !== JSON.stringify(content[k]))
                    .map((k) => (
                      <p key={k}>
                        <strong>{k}</strong> · {display(content[k])} → {display(template.content[k])}
                      </p>
                    ))}
                </details>
                <button disabled={blocked} onClick={() => load(false)}>
                  Load settings &amp; references
                </button>
                <button disabled={blocked} onClick={() => load(true)}>
                  Duplicate with samples
                </button>
              </>
            )}
            <label>
              Template name
              <input value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label>
              Version notes
              <input value={notes} onChange={(e) => setNotes(e.target.value)} />
            </label>
            <label>
              Optional reference source for checksum
              <input
                type="file"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  setSource({ source: '', source_hash: '' });
                  if (f)
                    void work(async () => {
                      setSource(await fingerprint(f));
                    });
                }}
              />
            </label>
            {picker && (
              <button
                onClick={() =>
                  work(async () => {
                    const [handle] = await picker.call(window);
                    setSource({ ...(await fingerprint(await handle.getFile())), handle });
                  })
                }
              >
                Watch a reference file
              </button>
            )}
            {source.source && (
              <p>
                {source.handle ? 'Watching while setup is open' : 'Checked once'} · {source.source}
                <button onClick={() => setSource({ source: '', source_hash: '' })}>Clear source</button>
              </p>
            )}
            <button
              disabled={
                !project ||
                !name ||
                !content.targets.length ||
                failed ||
                (!!template?.source_hash &&
                  !!source.source_hash &&
                  template.source_hash !== source.source_hash &&
                  template.name === name)
              }
              onClick={() =>
                work(async () => {
                  await api('projects/templates', {
                    project,
                    name,
                    notes,
                    content,
                    source: source.source,
                    source_hash: source.source_hash,
                  });
                  setTemplate(null);
                  await refresh();
                  setStatus('Version saved. Validate before use.');
                })
              }
            >
              Save as new version
            </button>
          </details>
          {library && !blocked && (
            <PoolImport
              key={project}
              project={project}
              defaults={library.maps[project] || {}}
              content={content}
              registered={files}
            />
          )}
        </fieldset>
        <p role="status">{busy ? 'Checking…' : status}</p>
      </details>
    </>
  );
}
