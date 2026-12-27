import { render, screen, act, fireEvent, cleanup } from '@testing-library/react';
import { it, expect, vi, afterEach } from 'vitest';
import { matchPools } from '../components/PoolImport';
import { ExportIntegrity } from '../components/ExportIntegrity';
import { BackendWarning } from '../components/BackendWarning';
const calls = vi.hoisted(() => ({ api: vi.fn() }));
vi.mock('../api/client', () => ({ api: calls.api }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  calls.api.mockReset();
});

it('requires one exact same-suffix pair per pool and rejects unused FASTQ', () => {
  const pools = [{ id: 'Sample_02', samples: [], rows: [2, 3] }];
  const files = ['Sample_02_R1_001.fastq.gz', 'Sample_02_R2_001.fastq.gz'].map((name) => ({
    name,
    source: new File([], name),
  }));
  expect(matchPools(pools, files).errors).toEqual([]);
  for (const invalid of [
    files.slice(1),
    [...files, files[0]],
    [...files, { ...files[0], name: 'other_R1.fq' }],
    [files[0], { ...files[1], name: 'Sample_02_R2_002.fastq.gz' }],
  ])
    expect(matchPools(pools, invalid).errors.length).toBeGreaterThan(0);
});
it('shares one scientific and workbook check with no overlapping requests', async () => {
  vi.useFakeTimers();
  let release!: (v: unknown) => void;
  calls.api.mockImplementation(
    () =>
      new Promise((r) => {
        release = r;
      }),
  );
  const fail = vi.fn();
  render(<ExportIntegrity workspaceId="A" onFailure={fail} />);
  fireEvent.focus(window);
  await act(() => vi.advanceTimersByTimeAsync(45000));
  expect(calls.api).toHaveBeenCalledTimes(1);
  await act(async () => release({ state: 'UNCHANGED', message: 'Verified' }));
  calls.api.mockRejectedValueOnce(new Error('WORKSPACE_CHANGED'));
  await act(() => vi.advanceTimersByTimeAsync(10001));
  expect(calls.api).toHaveBeenCalledTimes(2);
  expect(fail).toHaveBeenCalledTimes(1);
});
it('jumps to the requested failed sample', () => {
  const onQC = vi.fn();
  render(
    <BackendWarning
      onQC={onQC}
      notice={{
        total_samples: 19,
        affected_samples: 1,
        failures: [
          {
            sample_id: 'P04',
            sample_name: 'four',
            target: 'T',
            run_id: 'r',
            reference: null,
            reason_codes: ['FAILED'],
          },
        ],
      }}
    />,
  );
  fireEvent.click(screen.getByText('QC · P04'));
  expect(onQC).toHaveBeenCalledWith('P04');
});
