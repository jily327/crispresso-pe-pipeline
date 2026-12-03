import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import { SetupWizard, TargetAnnotations, Review } from '../pages/SetupWizard';
import type { DraftView, DraftValidation, PlanPreview } from '../models/setup';
const calls=vi.hoisted(()=>({api:vi.fn()}));
vi.mock('../api/client',()=>({api:calls.api,ViewerFailure:class extends Error{}}));
const empty:DraftView={draft_id:'opaque',revision:0,validation:null,content:{analysis_name:'',input_mode:'run',r1:null,r2:null,demux:null,samples:[],analysis_mode:null,analysis_profile:null,targets:[],library_profile:'qi_hitom_v1',trim_r1:'',trim_r2:'',min_analyzable_reads:'1000',output_root:null,workspace_name:''}};
const preview:PlanPreview={preview_contract:'analysis-plan-preview-v1',executable:false,analysis_name:'Backend study',analysis_mode:'indel_nuclease',analysis_profile:'advanced',source_mode:'run',sample_count:'7',sample_ids:['backend-sample'],samples:[{name:'biological design',value:'Authoritative metadata'}],inputs:[],target_name:'backend-target',copy_count:'1',targets:[{target_name:'backend-target',copy_name:'single',wt_sequence:'ACGT',intended_sequence:null,annotation:[{name:'selected_window',value:'"W1"'},{name:'coordinates',value:'"31-32_39-40"'}],scientific_configuration:[{name:'ignore_substitutions',value:'false'}],configuration_notes:['Current insertion semantics require both anchors.']}],configuration:[],stages:[],output_proposal:null,scientific_identity_sha256:'scientific-digest',plan_identity_sha256:'plan-digest',backend_identity:[],deferred:['Scientific execution']};
let current:DraftView;
beforeEach(()=>{current=structuredClone(empty);calls.api.mockReset();vi.spyOn(window,'confirm').mockReturnValue(true);calls.api.mockImplementation(async(path:string,body?:any,method?:string)=>{
  if(path==='setup/capabilities')return {files:[],scientific_execution:false};
  if(path==='drafts')return structuredClone(current);
  if(method==='PATCH'){current={...current,revision:current.revision+1,content:body.content};return structuredClone(current)}
  if(path.endsWith('/validate'))return {revision:current.revision,draft_digest:'draft',status:'VALID',issues:[],targets:preview.targets,preview};
  if(path.includes('/preview?'))return preview;
  return null;
})});
async function ready(){render(<SetupWizard/>);await screen.findByLabelText('Analysis name');return userEvent.setup()}
async function mode(user:ReturnType<typeof userEvent.setup>,name:string){await user.click(screen.getByRole('button',{name:'2. Mode'}));await user.click(screen.getByRole('radio',{name:new RegExp(name)}));await user.click(screen.getByRole('button',{name:'3. Target'}))}
it('requires explicit mode and warns before discarding mode-specific fields',async()=>{const user=await ready();await user.click(screen.getByRole('button',{name:'2. Mode'}));for(const radio of screen.getAllByRole('radio'))expect(radio).not.toBeChecked();await mode(user,'Precise Edit');await user.type(screen.getByLabelText('pegRNA spacer'),'ACGT');await mode(user,'Indel / Nuclease');expect(window.confirm).toHaveBeenCalled();expect(screen.queryByLabelText('pegRNA spacer')).not.toBeInTheDocument();expect(screen.getByLabelText(/Quantification window coordinates/)).toBeVisible()});
it('retains entered PE fields when mode switch is cancelled',async()=>{const user=await ready();await mode(user,'Precise Edit');await user.type(screen.getByLabelText('pegRNA spacer'),'ACGT');vi.mocked(window.confirm).mockReturnValue(false);await mode(user,'Indel / Nuclease');expect(screen.getByLabelText('pegRNA spacer')).toHaveValue('ACGT')});
it('defaults TIGR to W2 and renders backend selected-window values',async()=>{const user=await ready();await mode(user,'Indel / Nuclease');await user.selectOptions(screen.getByLabelText('Target profile'),'tigr_tas_v1');expect(screen.getByLabelText('Selected window')).toHaveValue('W2');await user.selectOptions(screen.getByLabelText('Selected window'),'W1');await user.click(screen.getByRole('button',{name:'Validate draft'}));await screen.findByRole('region',{name:'Backend target preview'});expect(screen.getByText('"31-32_39-40"')).toBeVisible();expect(screen.getByText('"W1"')).toBeVisible();await user.selectOptions(screen.getByLabelText('Selected window'),'W4');expect(screen.queryByRole('region',{name:'Backend target preview'})).not.toBeInTheDocument()});
it('shows backend-owned locked configuration without editable defaults',async()=>{const user=await ready();await mode(user,'Indel / Nuclease');await user.click(screen.getByRole('button',{name:'Validate draft'}));await screen.findByRole('region',{name:'Backend target preview'});await user.click(screen.getByRole('button',{name:'4. Configuration'}));await user.click(screen.getByText('View full qualified scientific configuration'));const table=screen.getByRole('table',{name:'Backend resolved scientific configuration (read-only)'});expect(within(table).getByText('false')).toBeVisible();expect(within(table).queryByRole('textbox')).not.toBeInTheDocument();expect(screen.getByText('Current insertion semantics require both anchors.')).toBeVisible()});
it('maps backend errors to fields, focuses first invalid input and blocks Review',async()=>{const user=await ready();await mode(user,'Indel / Nuclease');const normal=calls.api.getMockImplementation()!;calls.api.mockImplementation((path,...args)=>path.endsWith('/validate')?Promise.resolve({revision:current.revision,draft_digest:'bad',status:'INVALID',preview:null,targets:[],issues:[{severity:'ERROR',step:'target',field:'targets.0.quantification_window_coordinates',code:'BAD_WINDOW',message:'Sentinel is not a window',detail:null}]}):normal(path,...args));await user.click(screen.getByRole('button',{name:'4. Configuration'}));await user.click(screen.getByRole('button',{name:'5. Review'}));await waitFor(()=>expect(screen.getByLabelText(/Quantification window coordinates/)).toHaveAttribute('aria-invalid','true'));expect(screen.getByLabelText(/Quantification window coordinates/)).toHaveFocus();expect(screen.queryByRole('region',{name:'Validated plan preview'})).not.toBeInTheDocument();expect(calls.api.mock.calls.some(([p])=>p.includes('/preview?'))).toBe(false)});
it.each(['save','validation','preview'])('rejects stale %s response after edits',async phase=>{const user=await ready();let release!:(v:any)=>void;const gate=new Promise(resolve=>release=resolve);const normal=calls.api.getMockImplementation()!;calls.api.mockImplementation(async(path,...args)=>{const value=await normal(path,...args);if((phase==='save'&&args[1]==='PATCH')||(phase==='validation'&&path.endsWith('/validate'))||(phase==='preview'&&path.includes('/preview?')))return gate;return value});await user.click(screen.getByRole('button',{name:'5. Review'}));await waitFor(()=>expect(calls.api.mock.calls.some(([p,b,m])=>phase==='save'?m==='PATCH':phase==='validation'?p.endsWith('/validate'):p.includes('/preview?'))).toBe(true));await user.type(screen.getByLabelText('Analysis name'),'Newer edits');await act(async()=>release(phase==='save'?structuredClone(current):phase==='validation'?{revision:current.revision,status:'VALID',issues:[],targets:preview.targets,preview}:preview));await waitFor(()=>expect(screen.getByRole('button',{name:'Validate draft'})).toBeEnabled());expect(screen.queryByRole('region',{name:'Validated plan preview'})).not.toBeInTheDocument();expect(screen.getByLabelText('Analysis name')).toHaveValue('Newer edits')});
it('Review displays only backend preview and execution stays disabled',async()=>{const user=await ready();await user.type(screen.getByLabelText('Analysis name'),'Local name');await user.click(screen.getByRole('button',{name:'5. Review'}));await screen.findByRole('region',{name:'Validated plan preview'});expect(screen.getByRole('heading',{name:'Backend study'})).toBeVisible();expect(screen.getByText(/7 biological samples/)).toBeVisible();expect(screen.getByText('scientific-digest')).toBeVisible();expect(screen.getByRole('button',{name:'Run Analysis'})).toBeDisabled()});
it('renders arbitrary backend annotations without deriving coordinates',()=>{render(<TargetAnnotations targets={preview.targets}/>);expect(screen.getByText('"31-32_39-40"')).toBeVisible()});
it('keeps Review non-executable without a launch endpoint',()=>{render(<Review plan={preview}/>);expect(screen.getByRole('button',{name:'Run Analysis'})).toBeDisabled();expect(calls.api).not.toHaveBeenCalled()});

it('reveals a filtered-out sample before focusing its backend error',async()=>{const user=await ready();await user.click(screen.getByRole('button',{name:'Add sample'}));await user.type(screen.getByLabelText('Filter sample names'),'hidden');const normal=calls.api.getMockImplementation()!;calls.api.mockImplementation((path,...args)=>path.endsWith('/validate')?Promise.resolve({revision:current.revision,draft_digest:'bad',status:'INVALID',preview:null,targets:[],issues:[{severity:'ERROR',step:'samples',field:'samples.0.sample_name',code:'REQUIRED',message:'Sample name required',detail:null}]}):normal(path,...args));await user.click(screen.getByRole('button',{name:'5. Review'}));await waitFor(()=>expect(document.getElementById('samples.0.sample_name')).toHaveFocus());expect(screen.getByLabelText('Filter sample names')).toHaveValue('')});

it.each(['biological_replicate','block_id'])('focuses backend sample %s errors without allowing Review',async field=>{
  const user=await ready();await user.click(screen.getByRole('button',{name:'Add sample'}));
  await user.type(screen.getByLabelText('Filter sample names'),'hidden');
  const normal=calls.api.getMockImplementation()!;
  calls.api.mockImplementation((path,...args)=>path.endsWith('/validate')?Promise.resolve({revision:current.revision,draft_digest:'invalid',status:'INVALID',preview:null,targets:[],issues:[{severity:'ERROR',step:'samples',field:`samples.0.${field}`,code:field==='block_id'?'SCHEMA_VALIDATION':'DUPLICATE_BIOLOGICAL_REPLICATE',message:'Backend metadata constraint',detail:null}]}):normal(path,...args));
  await user.click(screen.getByRole('button',{name:'5. Review'}));
  await waitFor(()=>expect(document.getElementById(`samples.0.${field}`)).toHaveFocus());
  expect(document.getElementById(`samples.0.${field}`)).toHaveAttribute('aria-invalid','true');
  expect(screen.getByLabelText('Filter sample names')).toHaveValue('');
  expect(screen.queryByRole('region',{name:'Validated plan preview'})).not.toBeInTheDocument();
  expect(calls.api.mock.calls.some(([p])=>p.includes('/preview?'))).toBe(false);
});

it('keeps other nuclease copies when changing a window or target profile',async()=>{
  const user=await ready();
  await mode(user,'Indel / Nuclease');
  await user.type(screen.getByLabelText('Copy name'),'copyOne');
  await user.click(screen.getByRole('button',{name:'Add copy'}));
  const second=within(screen.getByRole('group',{name:'Target copy 2'}));
  await user.type(second.getByLabelText('Copy name'),'copyTwo');
  await user.selectOptions(second.getByLabelText('Target profile'),'tigr_tas_v1');
  await user.selectOptions(second.getByLabelText('Selected window'),'W3');
  expect(screen.getByDisplayValue('copyOne')).toBeVisible();
  expect(second.getByLabelText('Copy name')).toHaveValue('copyTwo');
  expect(second.getByLabelText('Selected window')).toHaveValue('W3');
});

it('defaults newly selected modes to Standard profile and blocks unsupported Standard targets without silent switching',async()=>{
  const user=await ready();
  await user.click(screen.getByRole('button',{name:'2. Mode'}));
  await user.click(screen.getByRole('radio',{name:/Precise Edit/}));
  const standardRadio=screen.getByRole('radio',{name:/Standard — CRISPResso2-based analysis/});
  const advancedRadio=screen.getByRole('radio',{name:/Advanced — CRISPResso2 plus independent verification/});
  expect(standardRadio).toBeChecked();
  expect(advancedRadio).not.toBeChecked();
  const normal=calls.api.getMockImplementation()!;
  calls.api.mockImplementation((path,...args)=>{
    if(path.endsWith('/validate')&&current.content.analysis_profile!=='advanced'){
      return Promise.resolve({revision:current.revision,draft_digest:'unsupported',status:'INVALID',preview:null,targets:[],issues:[{severity:'ERROR',step:'mode',field:'analysis_profile',code:'STANDARD_PROFILE_UNSUPPORTED',message:'Standard profile does not support RTT copy polymorphism; switch to Advanced.',detail:null}]});
    }
    return normal(path,...args);
  });
  await user.click(screen.getByRole('button',{name:'4. Configuration'}));
  await user.click(screen.getByRole('button',{name:'Validate & Review'}));
  await waitFor(()=>expect(document.getElementById('analysis_profile')).toHaveFocus());
  expect(screen.getByRole('radio',{name:/Standard — CRISPResso2-based analysis/})).toBeChecked();
  expect(screen.getAllByText(/Standard profile does not support RTT copy polymorphism/).length).toBeGreaterThan(0);
  expect(screen.queryByRole('region',{name:'Validated plan preview'})).not.toBeInTheDocument();
  await user.click(screen.getByRole('radio',{name:/Advanced — CRISPResso2 plus independent verification/}));
  await user.click(screen.getByRole('button',{name:'5. Review'}));
  await screen.findByRole('region',{name:'Validated plan preview'});
  expect(screen.getByText('Advanced — CRISPResso2 plus independent verification')).toBeVisible();
});
