import { useEffect, useState } from 'react';

export type Source = { source: string; source_hash: string; handle?: Pick<FileSystemFileHandle, 'getFile'> };
export async function fingerprint(file: File): Promise<Source> {
  if (file.size > 16777216) throw Error('Choose a reference source up to 16 MiB.');
  const bytes = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
  return {
    source: file.name,
    source_hash: Array.from(new Uint8Array(bytes), (v) => v.toString(16).padStart(2, '0')).join(''),
  };
}

// The handle is session-local. Never send it to the server or persist permissions.
export function useReferenceWatch(source: Source) {
  const [failed, setFailed] = useState<Source | null>(null);
  useEffect(() => {
    const handle = source.handle;
    if (!handle) return;
    let active = true,
      checking = false,
      timer: number | undefined;
    async function check() {
      if (!active || checking || !handle) return;
      checking = true;
      window.clearTimeout(timer);
      try {
        const current = await fingerprint(await handle.getFile());
        if (current.source_hash !== source.source_hash || current.source !== source.source)
          throw Error('Reference changed');
        if (active) timer = window.setTimeout(check, 30000);
      } catch {
        if (active) {
          setFailed(source);
          active = false;
        }
      } finally {
        checking = false;
      }
    }
    window.addEventListener('focus', check);
    void check();
    return () => {
      active = false;
      window.clearTimeout(timer);
      window.removeEventListener('focus', check);
    };
  }, [source]);
  return failed === source;
}
