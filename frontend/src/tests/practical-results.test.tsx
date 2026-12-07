import {render,screen,within} from '@testing-library/react';
import {expect,it,vi} from 'vitest';
import {Overview,Samples} from '../pages/Results';
import type {WorkspaceView} from '../models/api';
import peRaw from './fixtures/pe.json';
const view={...peRaw,analysis_profile:'advanced',pre_policy_archive:false,scientific_panels:[],measurement_rows:[],native_runs:[],minimum_biological_replicates:null,contrasts:peRaw.contrasts.map(c=>({...c,minimum_p:null,limited_resolution:false,warnings:[]})),groups:peRaw.groups.map(g=>({...g,descriptive_statistics_version:null,sample_sd:null,sample_sd_percentage:null,pooled_read_fraction:null})),observations:peRaw.observations.map(o=>({...o,sample_role:"experimental",biological_eligible:true,label:o.metric_name==='target_crispresso_native_pe'?'CRISPResso Prime-edited reference fraction':o.label,numerator_label:'Authoritative numerator',definition:'Authoritative stored definition'}))} as WorkspaceView;
it('shows both primary fractions and exact stored integers simultaneously',()=>{
  const v=structuredClone(view);const primary=v.observations.find(o=>o.metric_name==='total_precise_pe')!;const native=v.observations.find(o=>o.sample_id===primary.sample_id&&o.metric_name==='target_crispresso_native_pe')!;
  primary.percentage='12.345%';primary.numerator='999';primary.denominator='1';native.percentage='67.891%';
  render(<Samples view={v} sample={primary.sample_id} series={primary.series_id} onDownload={vi.fn()} onError={vi.fn()}/>);
  const table=within(screen.getByRole('table',{name:'Primary PE metrics across biological samples'}));
  expect(table.getByRole('columnheader',{name:'Exact intended PE'})).toBeVisible();expect(table.getByRole('columnheader',{name:'CRISPResso Prime-edited reference fraction'})).toBeVisible();
  expect(table.getByText('12.345%')).toBeVisible();expect(table.getByText('67.891%')).toBeVisible();expect(table.getByText('999 / 1')).toBeVisible();
});
it('retains blocked/null and routing diagnostics without a zero substitute',()=>{
  const v=structuredClone(view);const primary=v.observations.find(o=>o.metric_name==='total_precise_pe')!;
  primary.status='BLOCKED';primary.percentage=null;primary.fraction=null;primary.numerator=null;primary.denominator=null;primary.reasons=['SCIENCE_GATE'];
  const routed=v.observations.find(o=>o.routing_conditioned)!;
  render(<Samples view={v} sample={primary.sample_id} series={routed.series_id} onDownload={vi.fn()} onError={vi.fn()}/>);
  const row=within(screen.getByRole('table',{name:'Primary PE metrics across biological samples'})).getByText('SCIENCE_GATE').closest('tr')!;
  expect(within(row).getByText('— / —')).toBeVisible();expect(within(row).queryByText('0%')).not.toBeInTheDocument();
  expect(screen.getByText(/Copy-specific routed diagnostics:/)).toBeVisible();
});
it('separates contaminated PCR negative controls out of biological primary PE table',()=>{
  const v=structuredClone(view);
  const ctrlSample=v.observations.find(o=>o.metric_name==='total_precise_pe')!.sample_id;
  v.observations.forEach(o=>{if(o.sample_id===ctrlSample){o.sample_role='pcr_negative_control';o.biological_eligible=false;o.percentage='90%';}});
  const primary=v.observations.find(o=>o.metric_name==='total_precise_pe'&&o.sample_id!==ctrlSample)!;
  render(<Samples view={v} sample={primary.sample_id} series={primary.series_id} onDownload={vi.fn()} onError={vi.fn()}/>);
  const bioTable=within(screen.getByRole('table',{name:'Primary PE metrics across biological samples'}));
  expect(bioTable.queryByText(ctrlSample)).not.toBeInTheDocument();
  const qcTable=within(screen.getByRole('table',{name:'Non-biological control and technical QC samples (excluded from biological inference)'}));
  expect(qcTable.getByText('pcr_negative_control (QC only)')).toBeVisible();
});
it('presents native CRISPResso2 PE as the primary result in Standard profile without showing skipped Exact intended PE as unavailable',()=>{
  const v=structuredClone(view);v.analysis_profile='standard';
  v.observations.forEach(o=>{
    if(o.metric_name==='total_precise_pe'){
      o.status='NOT_ASSESSABLE';o.percentage=null;o.fraction=null;o.numerator=null;o.denominator=null;o.reasons=['ADVANCED_ANALYSIS_NOT_REQUESTED'];
    }
  });
  const native=v.observations.find(o=>o.metric_name==='target_crispresso_native_pe')!;
  native.percentage='28.5714%';native.numerator='30';native.denominator='105';
  const {unmount}=render(<Overview view={v} sample={native.sample_id} series={native.series_id} onDownload={vi.fn()} onError={vi.fn()}/>);
  expect(screen.getByRole('heading',{name:'CRISPResso Prime-edited reference fraction'})).toBeVisible();
  expect(screen.queryByRole('heading',{name:'Exact intended PE'})).not.toBeInTheDocument();
  expect(screen.getByText('30 / 105')).toBeVisible();
  unmount();
  render(<Samples view={v} sample={native.sample_id} series={native.series_id} onDownload={vi.fn()} onError={vi.fn()}/>);
  const table=within(screen.getByRole('table',{name:'Primary PE metrics across biological samples'}));
  expect(table.getByRole('columnheader',{name:'CRISPResso Prime-edited reference fraction'})).toBeVisible();
  expect(table.queryByRole('columnheader',{name:'Exact intended PE'})).not.toBeInTheDocument();
});
