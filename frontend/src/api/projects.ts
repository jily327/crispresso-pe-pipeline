import type { DraftContent, PlanPreview, DraftView } from '../models/setup';
import { ViewerFailure } from './client';

export type Template = {
  project: string;
  name: string;
  notes: string;
  version: number;
  content: DraftContent;
  reference: string;
  checksum: string;
  source: string;
  source_hash: string;
};
export type IndexRow = {
  project: string;
  snapshot: string;
  label: string;
  registration: string | null;
  notes: string;
  date: string;
  mode: string;
  targets: string[];
  version: string;
  inputs: string;
  warnings: boolean;
  samples: string[];
  reference?: string;
};
export type Library = {
  templates: Template[];
  maps: Record<string, Record<string, string>>;
  runs: IndexRow[];
};
export const message = (e: unknown) =>
  e instanceof ViewerFailure ? e.detail.detail || e.detail.message : String(e);
export const submission = (draft: DraftView, plan: PlanPreview) => ({
  draft_id: draft.draft_id,
  revision: draft.revision,
  plan_identity_sha256: plan.plan_identity_sha256,
  scientific_identity_sha256: plan.scientific_identity_sha256,
});
export const projectName = () => sessionStorage.getItem('jade-project') || '';
export function remember(project: string) {
  sessionStorage.setItem('jade-project', project);
}
export const display = (v: unknown) =>
  typeof v === 'number'
    ? v.toLocaleString('en-US', { maximumFractionDigits: 2 })
    : typeof v === 'string'
      ? v
      : JSON.stringify(v);
