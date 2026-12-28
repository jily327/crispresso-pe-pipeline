import {BackendWarning} from '../components/BackendWarning';
import {ExportIntegrity} from '../components/ExportIntegrity';
import { useCallback, useEffect, useRef, useState } from 'react';
import type { Capabilities, ErrorDetail, Registration, Source, WorkspaceView } from '../models/api';
import { api, download, initializeToken, ViewerFailure } from '../api/client';
import { ThemeToggle } from '../components/ThemeToggle';
import { OpenOutput } from '../components/OpenOutput';
import { metricLabel, Status } from '../components/Common';
import { Overview, Samples, QC, Statistics, Provenance } from '../pages/Results';
import { SetupWizard } from '../pages/SetupWizard';
import { Run } from '../pages/Run';
import { Recovery } from '../pages/Recovery';
import type {RecoveryView} from '../models/recovery';
import type { JobView } from '../models/jobs';
const tabs=['Overview','Samples','QC','Statistics','Provenance'] as const;
type Tab=typeof tabs[number];
const pages={Overview,Samples,QC,Statistics,Provenance};

import type {DraftContent} from '../models/setup';
import {Projects} from '../pages/Projects';
import {ResultTools} from '../components/ResultTools';
function affected(v:WorkspaceView){
  const warning=JSON.parse(v.provenance?.find(f=>f.name==='partial_backend_failures')?.value||'null');
  return warning?.failures?.[0]?.sample_id||v.observations[0]?.sample_id||'';
}
export default function App() {
  const [jobId,setJobId]=useState(''),[wizardKey,setWizardKey]=useState(0);
  const [initialDraft,setInitialDraft]=useState<DraftContent>();
  const [started,setStarted]=useState(false);
  const [libraryMessage,setLibraryMessage]=useState('');
  async function refreshLibrary(){setBusy(true);try{const result=await api<{registrations:Registration[],limited:boolean}>('workspace-library/refresh',{});setCatalog(result.registrations);setSelected(previous=>result.registrations.some(r=>r.registration_id===previous)?previous:result.registrations[0]?.registration_id||'');setLibraryMessage(result.limited?'Discovery limit reached. Configure a narrower library root.':'Analysis library refreshed.')}catch{setLibraryMessage('Could not refresh the analysis library.')}finally{setBusy(false)}}
  const [recovery,setRecovery]=useState<RecoveryView|null>(null);
  const [flow,setFlow]=useState<'existing'|'new'|'run'|'recovery'|'projects'>('existing');
  const [catalog,setCatalog]=useState<Registration[]>([]);const [cap,setCap]=useState<Capabilities|null>(null);const [selected,setSelected]=useState('');
  const [view,setView]=useState<WorkspaceView|null>(null);const [error,setError]=useState<ErrorDetail|null>(null);const [busy,setBusy]=useState(false);
  const [tab,setTab]=useState<Tab>('Overview');const [sample,setSample]=useState('');const [series,setSeries]=useState('');const generation=useRef(0);const openedHeading=useRef<HTMLHeadingElement>(null);const focusOpened=useRef(false);
  const fail=useCallback((e:unknown)=>{setView(null);setError(e instanceof ViewerFailure ? e.detail : {code:'CONNECTION_FAILED',message:'The viewer could not verify the workspace. Results have been hidden.',detail:String(e),stage_id:null});},[]);
  useEffect(()=>{initializeToken();Promise.all([api<Capabilities>('capabilities'),api<Registration[]>('workspaces')]).then(([c,r])=>{setCap(c);setCatalog(r);setSelected(r[0]?.registration_id||'')}).catch(fail)},[fail]);
  useEffect(()=>{let active=true;api<JobView[]>('jobs').then(rows=>{if(!active||!Array.isArray(rows))return;const saved=sessionStorage.getItem('peanalyzer-job');const job=rows.find(j=>j.job_id===saved)||rows.find(j=>!['FAILED','CANCELLED','COMPLETED'].includes(j.state));if(job){setJobId(job.job_id);setFlow('run')}}).catch(()=>{});return()=>{active=false}},[]);
  function defaultMetric(v:WorkspaceView){return v.mode==='precise_edit'?'target_crispresso_native_pe':'indel_fraction'}
  function accepted(job:JobView){sessionStorage.setItem('peanalyzer-job',job.job_id);setJobId(job.job_id);setFlow('run');setStarted(false);setInitialDraft(undefined);setWizardKey(k=>k+1)}
  async function openResult(id:string,focusQC=false,failedSample?:string){const g=++generation.current;setBusy(true);setError(null);
    try{const v=await api<WorkspaceView>(`workspaces/${id}`);if(g!==generation.current)return;focusOpened.current=true;setView(v);setSample(focusQC?(failedSample||affected(v)):v.observations[0]?.sample_id||'');setSeries(v.observations.find(o=>!o.routing_conditioned&&o.copy_name===null&&o.metric_name===defaultMetric(v))?.series_id||'');setTab(focusQC?'QC':'Overview');setFlow('existing');setCatalog(await api<Registration[]>('workspaces'))}
    catch(e){if(g===generation.current){fail(e);throw e}}finally{if(g===generation.current)setBusy(false)}}
  useEffect(()=>{if(!busy&&view&&focusOpened.current){openedHeading.current?.focus();focusOpened.current=false}},[view,busy]);
  async function returnToResults(){
    if(view&&flow!=='existing'){
      const g=++generation.current;
      try{await api<void>(`workspaces/${view.workspace_id}/check`)}
      catch(e){if(g===generation.current)fail(e)}
      if(g!==generation.current)return;
    }
    setFlow('existing');
  }
  async function open() {
    if(busy)return;const g=++generation.current;setView(null);setError(null);setBusy(true);
    try {const v=await api<WorkspaceView>('workspaces/open',{registration_id:selected});if(g!==generation.current)return;
      focusOpened.current=true;setView(v);setSample(v.observations[0]?.sample_id||'');setSeries(v.observations.find(o=>!o.routing_conditioned&&o.copy_name===null&&o.metric_name===defaultMetric(v))?.series_id||'');setTab('Overview');
    }catch(e){if(g===generation.current){fail(e);setCatalog(await api<Registration[]>('workspaces'))}}finally{if(g===generation.current)setBusy(false)}
  }
  async function changeTab(next:Tab) {
    if(!view)return;const id=view.workspace_id;const g=++generation.current;setBusy(true);
    try {await api<void>(`workspaces/${id}/check`);if(g===generation.current)setTab(next)}catch(e){if(g===generation.current)fail(e)}finally{if(g===generation.current)setBusy(false)}
  }
  async function artifact(source:Source) {
    if(!view)return;try{await download(view.workspace_id,source.artifact_id,source.name)}catch(e){fail(e)}
  }
  const Component=pages[tab];
  const policy=JSON.parse(view?.provenance?.find(f=>f.name==='jade')?.value||'null');
  const sampleChoices=view?[...new Map(view.observations.map(o=>[o.sample_id,o])).values()]:[];
  const seriesChoices=view?[...new Map(view.observations.map(o=>[o.series_id,o])).values()].sort((a,b)=>Number(b.metric_name===defaultMetric(view))-Number(a.metric_name===defaultMetric(view))):[];
  return <><a className="skip-link" href={flow==='projects'?'#project-main':flow==='new'?'#setup-main':flow==='recovery'?'#recovery-main':flow==='run'?'#run-main':'#main'}>Skip to content</a><header className="app-header"><div className="brand"><img width="34" height="34" alt="" src="/jade.svg"/><strong>JADE</strong><span className="muted">Local analysis</span></div><ThemeToggle/><span className="read-only">Local · {cap?.package_version||'Local'}</span></header>
    <nav className="flow-nav" aria-label="Analysis paths"><button aria-pressed={flow==='projects'} onClick={()=>setFlow('projects')}>Projects &amp; queue</button><button aria-pressed={flow==='new'} onClick={()=>{setStarted(true);setFlow('new')}}>New Analysis</button><button aria-pressed={flow==='existing'} onClick={returnToResults}>Open Existing Analysis</button><button aria-pressed={flow==='recovery'} onClick={()=>{setRecovery(null);setFlow('recovery')}}>Recover Analysis</button>{jobId&&<button aria-pressed={flow==='run'} onClick={()=>setFlow('run')}>Run status</button>}</nav>
    {flow==='projects'&&<Projects onCopy={settings=>{
      if(started&&!window.confirm('Replace the open draft with a copy? Select the inputs and a new output before review.'))return;
      setInitialDraft(settings);setWizardKey(k=>k+1);setStarted(true);setFlow('new');
    }} onJob={id=>{setJobId(id);setFlow('run')}} onOpen={async (registration,snapshot)=>{
      const v=await api<WorkspaceView>('workspaces/open',{registration_id:registration});
      if(v.snapshot_id!==snapshot)throw Error('The saved snapshot changed. Review it in Open Existing Analysis.');
      setSelected(registration);await openResult(v.workspace_id);
    }}/>}
    <div hidden={flow!=='new'}>{started&&<SetupWizard initial={initialDraft} key={wizardKey} onAccepted={accepted}/>}</div>{flow==='run'&&jobId&&<Run jobId={jobId} onOpen={openResult} onRecovery={value=>{setRecovery(value);setFlow('recovery')}}/>}{flow==='recovery'&&<Recovery initial={recovery} onAccepted={accepted} onOpen={openResult}/>}<div hidden={flow!=='existing'}>
    <div className="workspace-bar"><label>Registered workspace<select value={selected} disabled={busy} onChange={e=>{setSelected(e.target.value);setView(null);setError(null)}}>{catalog.map(c=><option key={c.registration_id} value={c.registration_id}>{c.label}</option>)}</select></label><button className="primary" disabled={!selected} aria-disabled={busy} onClick={open}>Open and verify</button><button disabled={busy} onClick={()=>void refreshLibrary()}>Refresh library</button><span role="status">{libraryMessage}</span>{view&&<OpenOutput workspaceId={view.workspace_id}/>}{view&&<button disabled={busy} onClick={()=>{generation.current++;setView(null)}}>Close workspace</button>}<span role="status">{busy?'Verifying source integrity…':view?'✓ Verified snapshot':'Select an existing completed analysis'}</span></div>
    {error&&<section className="error-panel" role="alert"><h2>{error.message}</h2><p>No scientific results are displayed.</p><details><summary>Technical details</summary><p>{error.code}{error.stage_id&&` · ${error.stage_id}`}</p><pre>{error.detail}</pre></details></section>}
    {!view&&!error&&<main id="main" className="welcome"><p className="eyebrow">EXISTING ANALYSES</p><h1>Inspect verified results.</h1><p>Open a registered, completed JADE workspace to explore biological outcomes, population evidence and provenance.</p><div className="panel"><h2>One scientific source of truth</h2><p>Stored results are verified by Python before display. This viewer performs no analysis and leaves scientific workspaces unchanged.</p><p>Register another workspace with <code>peanalyzer-viewer --workspace PATH</code>.</p></div></main>}
    {view&&<div className="analysis"><section className="analysis-header"><div><p className="eyebrow">COMPLETED ANALYSIS</p><h1 ref={openedHeading} tabIndex={-1}>{view.label}</h1><p>Target {view.targets.join(', ')} · <strong>{view.mode==='precise_edit'?'Precise Edit':'Indel / Nuclease'}</strong>{policy?<span> · <strong>JADE {policy.mode[0].toUpperCase()+policy.mode.slice(1)}</strong> · Chromosome {policy.chromosome?'ON':'OFF'}{view.mode==='precise_edit'&&(' · Independent Exact PE '+(policy.exact?'ON':'OFF'))}</span>:<span> · Legacy calculation profile · {view.analysis_profile==='standard'?'Standard — CRISPResso2-based analysis':'Advanced'}</span>}</p></div><Status value="Verified"/></section>
      <BackendWarning notice={JSON.parse(view.provenance?.find(f=>f.name==='partial_backend_failures')?.value||'null')}
        onQC={id=>{setSample(id||affected(view));void changeTab('QC')}}/>
      <div className="scope-strip"><label>Biological sample<select value={sample} onChange={e=>setSample(e.target.value)}>{sampleChoices.map(o=><option key={o.sample_id} value={o.sample_id}>{o.sample_name} · {o.sample_id}</option>)}</select></label><label>Stored metric series<select value={series} onChange={e=>setSeries(e.target.value)}>{!series && <option value="">Missing primary result</option>}{[false,true].map(routed=><optgroup key={String(routed)} label={routed?'Copy-specific routed diagnostics':'Target measurements'}>{seriesChoices.filter(o=>o.routing_conditioned===routed).map(o=><option key={o.series_id} value={o.series_id}>{o.copy_name?`${o.copy_name} · `:''}{metricLabel(o)}{o.policy_id?` · ${o.policy_id}`:''} · {o.target}</option>)}</optgroup>)}</select></label></div>
      <div className="jade-actions"><button onClick={()=>changeTab('QC')}>View QC details</button>
      {view.native_runs?.filter(r=>r.sample_id===sample && r.run_id.startsWith('comparator/') || r.sample_id===sample && ['native_panel','single_reference'].includes(r.run_id)).map(run=>{
        const file=run.files.find(f=>f.role==='report')?.source;
        return file?.downloadable && <button key={run.run_id} onClick={()=>artifact(file)}>Download CRISPResso report · {run.run_id}</button>})}</div>
      {flow==='existing'&&<ExportIntegrity key={view.workspace_id} workspaceId={view.workspace_id} onFailure={fail}/>}<ResultTools key={view.workspace_id+series} view={view} series={series} onFailure={fail}/><nav aria-label="Result views"><div className="tabs" role="tablist">{tabs.map((t,i)=><button key={t} role="tab" id={`tab-${t}`} aria-controls="result-panel" aria-selected={tab===t} tabIndex={tab===t?0:-1} onClick={()=>changeTab(t)} onKeyDown={e=>{if(['ArrowRight','ArrowLeft','Home','End'].includes(e.key)){e.preventDefault();const n=e.key==='Home'?0:e.key==='End'?4:(i+(e.key==='ArrowRight'?1:4))%5;document.getElementById(`tab-${tabs[n]}`)?.focus();void changeTab(tabs[n])}}}>{t}</button>)}</div></nav>
      <main id="main"><section id="result-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} aria-busy={busy}><Component view={view} sample={sample} series={series} onDownload={artifact} onError={fail}/></section></main>
    </div>}</div><footer>JADE · Jo's Analyzer for DNA Editing</footer></>;
}
