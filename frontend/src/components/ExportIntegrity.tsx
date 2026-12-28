import { useEffect, useState, useRef } from 'react';
import { api, workbook } from '../api/client';
type ExportState = { state: string; message: string; warning: string | null };
export function ExportIntegrity({
  workspaceId,
  onFailure,
}: {
  workspaceId: string;
  onFailure?: (error: unknown) => void;
}) {
  const [value, setValue] = useState<ExportState | null>(null),
    [error, setError] = useState('');
  const [checking, setChecking] = useState(false);
  const trigger = useRef(() => {});
  useEffect(() => {
    let active = true,
      pending = false,
      timer: ReturnType<typeof setTimeout>;
    async function check() {
      if (!active || pending) return;
      clearTimeout(timer);
      pending = true;
      setChecking(true);
      try {
        // Export status checks the scientific snapshot under the same store lock.
        const next = await api<ExportState>(`workspaces/${workspaceId}/export`);
        if (active) {
          setValue(next);
          setError('');
        }
      } catch (e) {
        if (active) {
          setError('Could not verify this workspace.');
          onFailure?.(e);
        }
      } finally {
        pending = false;
        if (active) {
          setChecking(false);
          timer = setTimeout(check, document.hidden ? 60000 : 10000);
        }
      }
    }
    function visible() {
      if (!document.hidden) void check();
    }
    trigger.current = check;
    setValue(null);
    void check();
    window.addEventListener('focus', visible);
    document.addEventListener('visibilitychange', visible);
    return () => {
      active = false;
      clearTimeout(timer);
      window.removeEventListener('focus', visible);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [workspaceId, onFailure]);
  if (value?.state === 'NOT_APPLICABLE') return null;
  return (
    <section className="callout" aria-label="Excel summary integrity">
      <strong>Excel summary integrity</strong>
      <p aria-live="polite">{error || value?.message || 'Checking the separate Excel export…'}</p>
      {value?.warning && (
        <p role="alert" className="field-issues">
          {value.warning}
        </p>
      )}
      <p>Scientific verification is independent of workbook edits and its Excel lock file.</p>
      {value && ['CONTENTS_MATCH', 'UNCHANGED'].includes(value.state) && (
        <button
          className="primary"
          onClick={() =>
            workbook(workspaceId).catch(() =>
              setError('Could not download the verified export. Recheck integrity.'),
            )
          }
        >
          Open Excel summary · download
        </button>
      )}
      <button disabled={checking} onClick={() => trigger.current()}>
        Check summary integrity
      </button>
    </section>
  );
}
