import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import { Run, sampleMinutes } from '../pages/Run';
import { Review } from '../pages/SetupWizard';
import type { JobView } from '../models/jobs';
import type { PlanPreview } from '../models/setup';
const calls=vi.hoisted(()=>({api:vi.fn()}));
vi.mock('../api/client',()=>({api:calls.api,ViewerFailure:class extends Error{}}));
let job:JobView;
beforeEach(()=>{
  calls.api.mockReset();
  HTMLDialogElement.prototype.showModal=function(){this.setAttribute('open','')};
  HTMLDialogElement.prototype.close=function(){this.removeAttribute('open')};
  job={job_contract:'analysis-job-v1',job_id:'opaque-job',draft_id:'draft',revision:3,state:'RUNNING',analysis_name:'Accepted study',analysis_mode:'indel_nuclease',target_name:'Backend target',output_proposal:'outputs / study',plan_identity_sha256:'plan',scientific_identity_sha256:'science',execution_spec_sha256:'spec',input_metadata:[],partial_backend_failures:null,warnings:[{severity:'WARNING',code:'SCIENTIFIC_GATE',step:'target',field:'targets',message:'Copy family remains blocked',detail:null}],stages:[{stage_id:'routing::sample::T1',kind:'routing',label:'Single-copy identity check',dependencies:[],output_path:'routing/sample/T1',status:'SKIPPED_SCIENTIFIC_GATE',reason_codes:['BACKEND_REASON']}],current_stage_id:'routing::sample::T1',finished_stages:7,total_stages:19,started_at:'backend-time',ended_at:null,elapsed_seconds:123.4,cancellable:true,error:null,workspace_id:null,latest_sequence:1};
  calls.api.mockImplementation(async(path:string)=>path.includes('/events?')?{items:[{sequence:1,timestamp:'backend-time',state:'RUNNING',status:'RUNNING',stage_id:null,stage_kind:null,reason_codes:[],code:null}],next_sequence:1,has_more:false}:structuredClone(job));
});
it('displays authoritative counts, stages, warnings and identities without percentage or science',async()=>{
  render(<Run jobId="opaque-job" onOpen={vi.fn()}/>);await screen.findByRole('heading',{name:'Accepted study'});
  expect(screen.getByText(/7 \/ 19 stages finished/)).toBeVisible();expect(screen.getByText(/123.4 seconds/)).toBeVisible();
  expect(screen.getByText('SKIPPED_SCIENTIFIC_GATE')).toBeVisible();expect(screen.getByText('BACKEND_REASON')).toBeVisible();
  expect(screen.getByText(/Copy family remains blocked/)).toBeVisible();expect(screen.getByText('science')).toBeVisible();
  expect(screen.getByRole('progressbar')).toHaveAttribute('value','7');expect(screen.getByRole('progressbar')).toHaveAttribute('max','19');expect(document.body.textContent).not.toContain('%');
  expect(calls.api.mock.calls.every(([path,body])=>path.startsWith('jobs/opaque-job')&&body===undefined)).toBe(true);
});
it('requires deliberate cancellation confirmation and submits no process or scientific parameters',async()=>{
  const user=userEvent.setup();render(<Run jobId="opaque-job" onOpen={vi.fn()}/>);
  await user.click(await screen.findByRole('button',{name:'Cancel analysis'}));expect(calls.api.mock.calls.some(([p])=>p.endsWith('/cancel'))).toBe(false);
  await user.click(screen.getByRole('button',{name:'Keep running'}));expect(screen.getByRole('button',{name:'Cancel analysis'})).toHaveFocus();
  await user.click(screen.getByRole('button',{name:'Cancel analysis'}));job.state='CANCELLING';job.cancellable=false;
  await user.click(screen.getByRole('button',{name:'Confirm cancellation'}));await screen.findByText(/Stopping the worker/);
  expect(calls.api).toHaveBeenCalledWith('jobs/opaque-job/cancel',{});
});
it('shows backend failure code, stage and message without fabricated results',async()=>{
  job.state='FAILED';job.cancellable=false;job.error={code:'BACKEND_REAL_CODE',stage_id:'metrics::sample::T1',message:'Backend qualification failed.',detail:'Actual backend diagnostic'};
  const user=userEvent.setup();render(<Run jobId="opaque-job" onOpen={vi.fn()}/>);await screen.findByText('Backend qualification failed.');
  await user.click(screen.getByText('Technical details'));expect(screen.getByText('Actual backend diagnostic')).toBeVisible();expect(screen.getByText(/BACKEND_REAL_CODE/)).toBeVisible();
  expect(screen.queryByRole('button',{name:'Open Results'})).not.toBeInTheDocument();
});
it('opens only the opaque verified workspace through the existing viewer callback',async()=>{
  job.state='COMPLETED';job.cancellable=false;job.workspace_id='verified-workspace';const open=vi.fn().mockResolvedValue(undefined);
  const user=userEvent.setup();render(<Run jobId="opaque-job" onOpen={open}/>);await user.click(await screen.findByRole('button',{name:'Open Results'}));
  expect(open).toHaveBeenCalledWith('verified-workspace');expect(screen.queryByRole('button',{name:'Cancel analysis'})).not.toBeInTheDocument();
});
it('reconnects to ordered prior events and state without starting another execution',async()=>{
  job.state='CANCELLING';job.cancellable=false;const {unmount}=render(<Run jobId="opaque-job" onOpen={vi.fn()}/>);
  await screen.findByText(/Stopping the worker/);unmount();render(<Run jobId="opaque-job" onOpen={vi.fn()}/>);await screen.findByText(/Stopping the worker/);
  await userEvent.setup().click(screen.getByText('Ordered job events'));expect(screen.getByText(/1 · backend-time/)).toBeVisible();
  expect(calls.api.mock.calls.every(([path,body])=>path!=='jobs'&&body===undefined)).toBe(true);
});
it.each([null,'registered output'])('Review Run requires a backend validated output: %s',async output=>{
  const plan={analysis_name:'Review',analysis_mode:'precise_edit',sample_count:'1',copy_count:'1',sample_ids:[],samples:[],inputs:[],targets:[],configuration:[],backend_identity:[],stages:[],output_proposal:output,deferred:[],scientific_identity_sha256:'science',plan_identity_sha256:'plan'} as unknown as PlanPreview;
  const run=vi.fn();render(<Review plan={plan} runAvailable onRun={run}/>);
  if(output){await userEvent.setup().click(screen.getByRole('button',{name:'Run Analysis'}));expect(run).toHaveBeenCalledOnce()}
  else expect(screen.getByRole('button',{name:'Run Analysis'})).toBeDisabled();
});
it('renders backend reuse distinctly without inventing execution',async()=>{
  job.stages[0].status='REUSED';
  render(<Run jobId="opaque-job" onOpen={vi.fn()}/>);
  expect(await screen.findByText('REUSED')).toBeVisible();
  expect(screen.getByText('BACKEND_REASON')).toBeVisible();
  expect(screen.queryByText('SKIPPED_SCIENTIFIC_GATE')).not.toBeInTheDocument();
});

it.each(['FINAL_VALIDATION','VIEWER_VERIFICATION'])('shows %s without changing RUNNING or permitting results',async status=>{
  job.current_stage_id=null;job.finished_stages=job.total_stages;
  calls.api.mockImplementation(async(path:string)=>path.includes('/events?')?{items:[{sequence:1,timestamp:'backend-time',state:'RUNNING',status,stage_id:null,stage_kind:null,reason_codes:[],code:null}],next_sequence:1,has_more:false}:structuredClone(job));
  render(<Run jobId="opaque-job" onOpen={vi.fn()}/>);
  expect(await screen.findByRole('heading',{name:'Final verification in progress'})).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('RUNNING');
  expect(screen.queryByText(/No scientific stage active/)).not.toBeInTheDocument();
  expect(screen.queryByRole('button',{name:'Open Results'})).not.toBeInTheDocument();
});
it('does not render an old verification phase over a terminal failure',async()=>{
  job.state='FAILED';job.error={code:'INVALID_WORKFLOW_OUTPUT',stage_id:null,message:'Final verification failed',detail:'Hash mismatch'};
  calls.api.mockImplementation(async(path:string)=>path.includes('/events?')?{items:[{sequence:1,status:'FINAL_VALIDATION',state:'RUNNING'}],next_sequence:1,has_more:false}:structuredClone(job));
  render(<Run jobId="opaque-job" onOpen={vi.fn()}/>);await screen.findByText('Final verification failed');
  expect(screen.queryByRole('heading',{name:'Final verification in progress'})).not.toBeInTheDocument();
});

it('estimates sample time only from sufficient completed work',()=>{
  const events=['RUNNING','REUSED','COMPLETED','COMPLETED','COMPLETED'].map((status,i)=>({
    status,stage_kind:'metrics',stage_id:'sample-'+i,timestamp:'2026-01-01T00:0'+i+':00Z'
  }));
  expect(sampleMinutes(events.slice(0,-1),3)).toBeNull();
  expect(sampleMinutes(events,3)).toBe(4);
  expect(sampleMinutes(events,0)).toBeNull();
});

it('shows completed backend failures separately from setup warnings and opens QC',async()=>{
  job.state='COMPLETED';
  job.workspace_id='verified-workspace';
  job.cancellable=false;
  job.partial_backend_failures={affected_samples:1,total_samples:19,failures:[
    {sample_id:'bc004',sample_name:'P04',target:'T1',reference:'chrA',run_id:'comparator/chrA',
     reason_codes:['BACKEND_EXECUTION_FAILED']}]};
  const open=vi.fn().mockResolvedValue(undefined);
  render(<Run jobId="opaque-job" onOpen={open}/>);
  const alert=await screen.findByRole('alert',{name:'Backend execution warning'});
  expect(alert).toHaveTextContent('Completed with warnings');
  expect(alert).toHaveTextContent('1 of 19');
  expect(alert).toHaveTextContent(/P04.*bc004.*chrA.*BACKEND_EXECUTION_FAILED/);
  await userEvent.setup().click(screen.getByRole('button',{name:'Review affected samples in QC'}));
  expect(open).toHaveBeenCalledWith('verified-workspace',true);
});
