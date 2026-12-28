import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, it, expect, vi } from 'vitest';
import { PoolImport, matchPools } from '../components/PoolImport';
import type { DraftContent } from '../models/setup';

const client = vi.hoisted(() => ({ api: vi.fn(), upload: vi.fn() }));
vi.mock('../api/client', () => ({ ...client, ViewerFailure: Error }));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});
const pools = [{ id: 'Mix', rows: [2], samples: [] }];
const files = ['Mix', 'Other', 'Homolog'].flatMap((id) =>
  [1, 2].map((i) => {
    const name = id + '_R' + i + '.fastq.gz';
    return { name, source: new File([], name) };
  }),
);
const excluded = [
  { pool: 'Mix', target: 'GeneB', row: 3 },
  { pool: 'Other', target: 'GeneB', row: 4 },
  { pool: 'Homolog', target: 'GeneA-homolog', row: 5 },
];

it('ignores only excluded-only pools and still checks the two mates for the selected pool', () => {
  const matched = matchPools(pools, files, excluded);
  expect(matched.errors).toEqual([]);
  expect(matched.ignored).toEqual(files.slice(2).map((f) => f.name));
  expect(matched.pairs[0].r1).toEqual([files[0]]);
  expect(matchPools(pools, files.slice(1), excluded).errors).toHaveLength(1);
  expect(
    matchPools(pools, [...files, { ...files[0], name: 'Unknown_R1.fastq.gz' }], excluded).errors,
  ).toEqual(['Unmatched FASTQ · Unknown_R1.fastq.gz']);
});

async function setup(mapped: boolean, targets = ['GeneA', 'GeneB']) {
  const content = {
    library_profile: 'custom',
    output_root: 'root',
    workspace_name: 'run',
    analysis_name: 'study',
    targets: [{ target_name: 'GeneA' }],
  } as DraftContent;
  client.upload.mockImplementation(async (path: string) => {
    const query = new URL(path, 'http://localhost').searchParams;
    const selected = query.get('target');
    return {
      sha256: 'abc',
      fields: ['pool_id', 'sample_role', 'target'],
      required: ['pool_id'],
      headers: ['pool_id', 'target', 'Extra', 'Notes'],
      sheet: 'Lab',
      sheets: ['Lab'],
      errors: [],
      pools: !mapped || selected ? pools : [],
      targets: mapped ? targets : [],
      excluded: mapped ? excluded : [],
      shared_barcodes:
        mapped && selected
          ? [{ pool: 'Mix', barcodes: ['A', 'B'], targets: ['GeneA', 'GeneB'], rows: [2, 3] }]
          : [],
      unmapped: ['Extra', 'Notes'],
    };
  });
  client.api.mockImplementation(async (path: string, body: any) => {
    if (path === 'drafts') return { draft_id: 'x' };
    if (path.endsWith('/validate')) return { status: 'VALID', issues: [] };
    if (path.includes('/preview')) return { target_name: 'GeneA', sample_count: 1, output_proposal: 'run' };
    return { draft_id: 'x', revision: 1, content: body?.content };
  });
  render(
    <PoolImport
      project="Lab"
      content={content}
      registered={files
        .slice(0, 2)
        .map((f) => ({
          file_id: f.name,
          label: f.name,
          kind: 'fastq',
          origin: 'launcher',
          sha256: null,
          size_bytes: null,
        }))}
      defaults={{}}
    />,
  );
  fireEvent.click(screen.getByText(/Match an Excel/));
  fireEvent.change(screen.getByLabelText('Workbook'), { target: { files: [new File([], 'lab.xlsx')] } });
  const picker = await screen.findByLabelText('target');
  expect((picker as HTMLSelectElement).value).toBe('');
  if (mapped) fireEvent.change(picker, { target: { value: 'target' } });
  fireEvent.click(screen.getByText('Validate & save mapping'));
  await screen.findByText(/Unmapped columns.*Extra.*Notes/);
}
const preview = 'Upload and validate all pools';
const queue = 'Queue all reviewed pools';
it('requires both explicit defaults and discards review when either confirmation changes', async () => {
  await setup(false);
  fireEvent.click(await screen.findByText('Use launcher files'));
  expect(screen.getByText(preview)).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/all rows.*GeneA/i));
  expect(screen.getByText(preview)).toBeDisabled();
  const roles = screen.getByLabelText(/all samples.*experimental/i);
  fireEvent.click(roles);
  fireEvent.click(screen.getByText(preview));
  expect(await screen.findByText(queue)).toBeEnabled();
  fireEvent.click(roles);
  fireEvent.click(roles);
  expect(screen.queryByText(queue)).toBeNull();
});

it('invalidates a reviewed selection, rechecks shared barcodes and requires exact mismatch confirmation', async () => {
  await setup(true);
  const select = async (label: string) => {
    fireEvent.change(await screen.findByLabelText('Batch target'), { target: { value: label } });
    fireEvent.click(await screen.findByText('Use launcher files'));
    expect(screen.getByText(preview)).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/all samples.*experimental/i));
    expect(screen.getByText(preview)).toBeDisabled();
    expect(screen.getByText(/does not guarantee/i)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText(/amplicons.*not similar/i));
  };
  await select('GeneA');
  fireEvent.click(screen.getByText(preview));
  await screen.findByText(queue);
  await select('GeneB');
  expect(screen.queryByText(queue)).toBeNull();
  expect(screen.getByText(preview)).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/refer to the same target/i));
  fireEvent.click(screen.getByText(preview));
  await screen.findByText(queue);
  const outputs = client.api.mock.calls
    .filter((c) => c[2] === 'PATCH')
    .map((c) => c[1].content.workspace_name);
  expect(outputs).toHaveLength(2);
  expect(outputs[0]).not.toBe(outputs[1]);
  fireEvent.click(screen.getByLabelText(/amplicons.*not similar/i));
  expect(screen.queryByText(queue)).toBeNull();
  expect(client.api.mock.calls.some((c) => c[0] === 'projects/queue')).toBe(false);
});

it('keeps targets distinct when their internal spaces differ', async () => {
  const names = ['Gene A', 'Gene  A'];
  await setup(true, names);
  const picker = (await screen.findByLabelText('Batch target')) as HTMLSelectElement;
  const choices = Array.from(picker.options).slice(1);
  expect(choices.map((o) => o.value)).toEqual(names);
  expect(choices[0].text).not.toBe(choices[1].text);
  for (const name of [...names].reverse()) {
    fireEvent.change(screen.getByLabelText('Batch target'), { target: { value: name } });
    await screen.findByText('Use launcher files');
    const query = new URL(client.upload.mock.calls.at(-1)![0], 'http://localhost').searchParams;
    expect(query.get('target')).toBe(name);
    expect(screen.getByLabelText('Batch target')).toHaveValue(name);
  }
});
