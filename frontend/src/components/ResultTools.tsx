import { useState } from 'react';
import { api, projectFile, ViewerFailure } from '../api/client';
import { display, Library, message, projectName, remember } from '../api/projects';
import type { WorkspaceView } from '../models/api';
import { Fields, metricLabel } from './Common';

export function ResultTools({
  view,
  series,
  onFailure,
}: {
  view: WorkspaceView;
  series: string;
  onFailure: (e: unknown) => void;
}) {
  const [project, setProject] = useState(projectName),
    [notes, setNotes] = useState(''),
    [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [style, setStyle] = useState('dot'),
    [color, setColor] = useState('#007f5f'),
    [reverse, setReverse] = useState(false);
  const [timing, setTiming] = useState<Record<string, unknown>>({}),
    [status, setStatus] = useState(''),
    [busy, setBusy] = useState(false);
  const row = view.observations.find((o) => o.series_id === series);
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setStatus('');
    try {
      await fn();
    } catch (e) {
      if (e instanceof ViewerFailure && ['WORKSPACE_CHANGED', 'WORKSPACE_NOT_OPEN'].includes(e.detail.code))
        onFailure(e);
      else setStatus(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <details
      className="project-tools"
      onToggle={(e) => {
        if (e.currentTarget.open)
          void act(async () => {
            const data = await api<Library>('projects/library');
            const prior = data.runs.find((r) => r.snapshot === view.snapshot_id);
            if (prior) {
              setProject(prior.project);
              setNotes(prior.notes);
              setDate(prior.date);
            }
            setTiming(await api('projects/timing/' + view.workspace_id));
          });
      }}
    >
      <summary>Project history, performance &amp; figures</summary>
      <fieldset disabled={busy}>
        <legend>Link this verified snapshot</legend>
        <label>
          Project
          <input value={project} onChange={(e) => setProject(e.target.value)} />
        </label>
        <label>
          Experiment date
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label>
          Notes
          <input value={notes} onChange={(e) => setNotes(e.target.value)} />
        </label>
        <button
          disabled={!project || !date}
          onClick={() =>
            act(async () => {
              await api('projects/register', { project, date, notes, workspace_id: view.workspace_id });
              remember(project);
              setStatus('Snapshot saved to project history.');
            })
          }
        >
          Save to project
        </button>
      </fieldset>
      {row && (
        <fieldset disabled={busy}>
          <legend>
            {metricLabel(row)} · {row.target}
          </legend>
          <p>
            Eligible reportable observations grouped by editor, treatment and DPI. Bars show unweighted means.
            Always check the denominator and replicate roles.
          </p>
          <label>
            Plot
            <select value={style} onChange={(e) => setStyle(e.target.value)}>
              {['dot', 'bar', 'box'].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label>
            Point color
            <input type="color" value={color} onChange={(e) => setColor(e.target.value)} />
          </label>
          <label>
            <input type="checkbox" checked={reverse} onChange={(e) => setReverse(e.target.checked)} /> Reverse
            groups
          </label>
          {['svg', 'pdf', 'png', 'tsv'].map((format) => (
            <button
              key={format}
              onClick={() =>
                act(() =>
                  projectFile(
                    'plot/' + view.workspace_id,
                    { series, style, color, reverse, format },
                    'JADE_series.' + format,
                  ),
                )
              }
            >
              {format === 'tsv' ? 'Prism / Excel TSV' : format.toUpperCase()}
            </button>
          ))}
        </fieldset>
      )}
      <p role="status">{busy ? 'Verifying…' : status}</p>
      {Object.keys(timing).length ? (
        <Fields
          caption="Performance · diagnostic only · cumulative times can overlap"
          values={Object.entries(timing).map(([name, v]) => ({ name, value: display(v) }))}
        />
      ) : (
        <p>No performance record available.</p>
      )}
    </details>
  );
}
