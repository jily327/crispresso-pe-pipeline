import type { DraftContent } from '../models/setup';
import { useEffect, useState } from 'react';
import { api, projectFile } from '../api/client';
import { display, Library, message, projectName, remember } from '../api/projects';
import { Table } from '../components/Common';

type Job = {
  project: string;
  id: string;
  name: string;
  state: string;
  target: string;
  output: string;
  seconds?: number;
  job_id?: string;
  reason?: string;
  warning?: boolean;
  repeat?: boolean;
};
type Queue = { queue: Job[]; history: Job[]; running: boolean; paused: boolean; error: string };
type Props = {
  onCopy: (settings: DraftContent) => void;
  onJob: (id: string) => void;
  onOpen: (registration: string, snapshot: string) => Promise<void>;
};

function QueuePanel({
  onJob,
  onRefresh,
  onCopy,
}: Pick<Props, 'onJob' | 'onCopy'> & { onRefresh: () => void }) {
  const [status, setStatus] = useState<Queue | null>(null),
    [error, setError] = useState(''),
    [keep, setKeep] = useState(false),
    [notify, setNotify] = useState(false),
    [awake, setAwake] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true,
      timer: ReturnType<typeof setTimeout>;
    let last: string | undefined;
    async function poll() {
      try {
        const s = await api<Queue>('projects/queue');
        if (!active) return;
        setStatus(s);
        const end = s.history.at(-1);
        if (end && last !== undefined && last !== end.id) {
          onRefresh();
          if (notify && Notification.permission === 'granted')
            new Notification('JADE · ' + end.state, { body: end.name });
        }
        last = end?.id || '';
      } catch (e) {
        if (active) setError(message(e));
      }
      if (active) timer = setTimeout(poll, 3000);
    }
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [revision, notify]);
  useEffect(() => {
    if (!awake || !status?.running) return;
    let handle: WakeLockSentinel | undefined,
      active = true;
    navigator.wakeLock
      .request('screen')
      .then((h) => {
        if (active) handle = h;
        else void h.release();
      })
      .catch(() => setError('Screen wake lock unavailable.'));
    return () => {
      active = false;
      void handle?.release();
    };
  }, [awake, status?.running]);
  async function control(action: string, id = '') {
    setError('');
    try {
      setStatus(await api('projects/control', { action, id, keep_going: keep }));
      setRevision((r) => r + 1);
    } catch (e) {
      setError(message(e));
    }
  }
  async function copy(job: Job) {
    try {
      const content = await api<DraftContent>('projects/history/' + job.id + '/settings');
      remember(job.project);
      onCopy(content);
    } catch (e) {
      setError(message(e));
    }
  }
  const done = status?.history.filter((r) => r.state === 'COMPLETED' && r.seconds) || [];
  const waiting = status?.queue.filter((r) => r.state === 'QUEUED').length || 0;
  return (
    <section className="project-tools">
      <h2>Analysis queue · all projects</h2>
      <p>
        One job runs at a time. Keep the local server running. Pausing lets the current job finish. After a
        restart, review interrupted outputs in Recovery.
      </p>
      <div className="project-line">
        <button
          className="primary"
          disabled={!status?.queue.length || status.running}
          onClick={() => {
            if (
              !status?.queue.some((j) => j.repeat) ||
              window.confirm('This queue includes a prior or duplicate analysis. Run in separate outputs?')
            )
              void control('start');
          }}
        >
          Start queue
        </button>
        <button disabled={!status?.running || status.paused} onClick={() => control('pause')}>
          Pause after current
        </button>
        <label>
          <input
            type="checkbox"
            disabled={status?.running}
            checked={keep}
            onChange={(e) => setKeep(e.target.checked)}
          />{' '}
          Continue independent jobs on failure, warning or timeout. Manual cancellation always stops the queue.
        </label>
        {'Notification' in window && (
          <button
            onClick={async () => setNotify(!notify && (await Notification.requestPermission()) === 'granted')}
          >
            {notify ? 'Disable' : 'Enable'} tab notifications
          </button>
        )}
        {'wakeLock' in navigator && (
          <label>
            <input type="checkbox" checked={awake} onChange={(e) => setAwake(e.target.checked)} /> Keep screen
            awake while visible
          </label>
        )}
      </div>
      <p role="status">
        {status?.running ? (status.paused ? 'Pausing' : 'Running') : 'Stopped'} · {waiting} waiting{' '}
        {waiting > 0 &&
          done.length > 0 &&
          ' · Rough waiting workload ' +
            Math.ceil((done.reduce((s, j) => s + j.seconds!, 0) * waiting) / done.length / 60) +
            ' min based on completed jobs'}
      </p>
      {(error || status?.error) && <p role="alert">{error || status?.error}</p>}
      <Table
        caption="Upcoming and recent jobs"
        headers={['Project', 'Analysis', 'Target', 'Output', 'State', 'Actions']}
      >
        {[...(status?.queue || []), ...(status?.history || []).slice().reverse()].map((job, i) => (
          <tr key={job.id}>
            <td>{job.project}</td>
            <td>{job.name}</td>
            <td>{job.target}</td>
            <td>{job.output}</td>
            <td>
              {job.state} {job.repeat && '· Previously analyzed or queued'} {job.reason}{' '}
              {job.warning && '· Review QC'}
            </td>
            <td>
              {job.state === 'QUEUED' ? (
                <>
                  <button disabled={!i} onClick={() => control('up', job.id)}>
                    Move up
                  </button>
                  <button onClick={() => control('remove', job.id)}>Remove</button>
                </>
              ) : (
                <>
                  {job.job_id && <button onClick={() => onJob(job.job_id!)}>Status / cancel</button>}
                  {i >= (status?.queue.length || 0) && (
                    <button onClick={() => copy(job)}>Copy to new analysis</button>
                  )}
                </>
              )}
            </td>
          </tr>
        ))}
      </Table>
    </section>
  );
}

type Difference = {
  sample: string;
  metric: string;
  copy: string | null;
  status: string;
  numerator: string | null;
  denominator: string | null;
  definition: string;
  reasons: string;
};
type Comparison = {
  matched: number;
  runs: {
    version: string;
    inputs: string;
    target_digest: string;
    profile: string;
    settings: string | null;
    timing: Record<string, unknown>;
  }[];
  references: unknown[];
  differences: { before?: Difference; after?: Difference }[];
};
type Disk = {
  breakdown: { label: string; sizes: { inputs: number; workspace: number } }[];
  bytes: number;
  duplicates: { sha256: string; size: number; files: string[] }[];
};
const result = (r?: Difference) =>
  r ? [r.status, (r.numerator ?? '—') + ' / ' + (r.denominator ?? '—'), r.reasons].join(' ') : 'Absent';
export function Projects({ onOpen, onJob, onCopy }: Props) {
  const [library, setLibrary] = useState<Library | null>(null),
    [project, setProject] = useState(projectName),
    [search, setSearch] = useState('');
  const [checked, setChecked] = useState<string[]>([]),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const [comparison, setComparison] = useState<Comparison | null>(null),
    [disk, setDisk] = useState<Disk | null>(null);
  function choose(ids: string[]) {
    setChecked(ids);
    setComparison(null);
    setDisk(null);
  }
  async function refresh() {
    try {
      setLibrary(await api<Library>('projects/library'));
    } catch (e) {
      setError(message(e));
    }
  }
  useEffect(() => {
    void refresh();
  }, []);
  const names = Array.from(
    new Set([...(library?.runs || []), ...(library?.templates || [])].map((r) => r.project)),
  );
  const rows =
    library?.runs.filter(
      (r) =>
        r.project === project &&
        [r.date, r.label, r.mode, r.notes, r.version, ...r.targets, ...r.samples, r.warnings ? 'warning' : '']
          .join(' ')
          .toLowerCase()
          .includes(search.toLowerCase()),
    ) || [];
  async function work(fn: () => Promise<void>) {
    setError('');
    setBusy(true);
    setComparison(null);
    setDisk(null);
    try {
      await fn();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  const selection = { project, snapshots: checked };
  return (
    <main id="project-main" className="projects">
      <p className="eyebrow">LOCAL LIBRARY</p>
      <h1>Projects &amp; queue</h1>
      <QueuePanel onCopy={onCopy} onJob={onJob} onRefresh={refresh} />
      <section className="project-tools">
        <h2>Analysis history</h2>
        <p>
          Link a verified result from its project tools, or queue a reviewed draft in New Analysis. Each
          export verifies the selected snapshots again. Search uses saved metadata.
        </p>
        <fieldset disabled={busy}>
          <legend>Find results</legend>
          <label>
            Project
            <select
              value={project}
              onChange={(e) => {
                setProject(e.target.value);
                remember(e.target.value);
                choose([]);
              }}
            >
              <option value="">Select a project</option>
              {names.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
          <label>
            Search results
            <input
              type="search"
              placeholder="Sample, target, date, QC…"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                choose([]);
              }}
            />
          </label>
          <button onClick={() => choose(rows.map((r) => r.snapshot))}>Select visible</button>
          <button onClick={() => choose([])}>Clear</button>
        </fieldset>
        <Table
          caption={rows.length + ' snapshots · ' + checked.length + ' selected'}
          headers={['Select', 'Date', 'Workspace', 'Target', 'Version', 'QC', 'Notes', 'Source']}
        >
          {rows.map((r) => (
            <tr key={r.snapshot}>
              <td>
                <input
                  disabled={busy}
                  aria-label={'Select ' + r.label}
                  type="checkbox"
                  checked={checked.includes(r.snapshot)}
                  onChange={(e) =>
                    choose(
                      e.target.checked ? [...checked, r.snapshot] : checked.filter((x) => x !== r.snapshot),
                    )
                  }
                />
              </td>
              <td>{r.date}</td>
              <td>
                <details>
                  <summary>{r.label}</summary>
                  {r.mode}
                  <br />
                  {r.snapshot}
                  <br />
                  {r.samples.map((s) => (
                    <p key={s}>{s}</p>
                  ))}
                </details>
              </td>
              <td>{r.targets.join(', ')}</td>
              <td>{r.version}</td>
              <td>{r.warnings ? 'Review' : '—'}</td>
              <td>{r.notes}</td>
              <td>
                {r.registration ? (
                  <button disabled={busy} onClick={() => work(() => onOpen(r.registration!, r.snapshot))}>
                    Open verified
                  </button>
                ) : (
                  'Register original folder'
                )}
              </td>
            </tr>
          ))}
        </Table>
        <div className="project-line">
          <button
            className="primary"
            disabled={busy || !checked.length}
            onClick={() => work(() => projectFile('report/summary', selection, 'JADE_Project_Summary.xlsx'))}
          >
            Project Excel
          </button>
          <button
            disabled={busy || checked.length !== 2}
            onClick={() => work(async () => setComparison(await api('projects/report/compare', selection)))}
          >
            Compare two
          </button>
          <button
            disabled={busy || !checked.length}
            onClick={() => work(async () => setDisk(await api('projects/report/storage', selection)))}
          >
            Check storage
          </button>
          <button
            disabled={busy || checked.length !== 1}
            onClick={() => work(() => projectFile('report/archive', selection, 'JADE_workspace.zip'))}
          >
            Copy workspace ZIP
          </button>
        </div>
        <p>
          ZIP includes internal scientific files up to 128 MiB. Retain all external inputs, keys and workbooks
          separately.
        </p>
        {error && <p role="alert">{error}</p>}
        {busy && <p role="status">Verifying selected sources…</p>}
        {comparison && (
          <>
            <h3>Snapshot comparison · {comparison.matched} unchanged rows</h3>
            <p>
              Input identities {comparison.runs[0].inputs === comparison.runs[1].inputs ? 'match' : 'differ'}.
              Target definitions{' '}
              {comparison.runs[0].target_digest === comparison.runs[1].target_digest ? 'match' : 'differ'}.
              Missing or incompatible series are shown separately.
            </p>
            {comparison.runs.map((r, i) => (
              <details key={i}>
                <summary>
                  {i ? 'B' : 'A'} · {r.version} · {r.profile} · settings and runtime
                </summary>
                <p>{r.settings}</p>
                <p>{display(r.timing)}</p>
              </details>
            ))}
            {comparison.references.length > 0 && (
              <details>
                <summary>Changed individual reference records · {comparison.references.length}</summary>
                <pre>{JSON.stringify(comparison.references, null, 2)}</pre>
              </details>
            )}
            <Table
              caption="Changed observations"
              headers={['Sample', 'Metric', 'Copy', 'Definition', 'A', 'B']}
            >
              {comparison.differences.map(({ before: a, after: b }, i) => {
                const r = (a || b)!;
                return (
                  <tr key={i}>
                    <td>{r.sample}</td>
                    <td>{r.metric}</td>
                    <td>{r.copy}</td>
                    <td>{r.definition.slice(0, 12)}</td>
                    <td>{result(a)}</td>
                    <td>{result(b)}</td>
                  </tr>
                );
              })}
            </Table>
          </>
        )}
        {disk && (
          <>
            <h3>{display(disk.bytes)} bytes in selected workspaces and direct inputs</h3>
            <p>Up to 100 largest duplicate groups. All files are protected.</p>
            <Table
              caption="Usage per run · shared inputs can recur"
              headers={['Workspace', 'Direct input bytes', 'Scientific output bytes']}
            >
              {disk.breakdown.map((row, i) => (
                <tr key={i}>
                  <td>{row.label}</td>
                  <td>{display(row.sizes.inputs)}</td>
                  <td>{display(row.sizes.workspace)}</td>
                </tr>
              ))}
            </Table>
            {disk.duplicates.map((d) => (
              <details key={d.sha256}>
                <summary>
                  {display(d.size)} bytes × {d.files.length}
                </summary>
                {d.sha256}
                <p>{d.files.join(' / ')}</p>
              </details>
            ))}
          </>
        )}
      </section>
    </main>
  );
}
