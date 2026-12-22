import { useEffect, useRef, useState } from 'react';
import type { WorkspaceView, Observation, Source, NucleaseDetail, AllelePage, Group } from '../models/api';
import { MeasurementCatalog } from '../components/MeasurementCatalog';
import { ScientificResults } from '../components/ScientificResults';
import { api } from '../api/client';
import { absent, exactLabel, ExactCoverage, metricLabel, nativeLabel, Fields, MetricCard, SourceLink, Status, Table } from '../components/Common';

type Props = { view: WorkspaceView; sample: string; series: string; onDownload: (s: Source) => void; onError: (e: unknown) => void };
export function Groups({ groups }: { groups: Group[] }) {
  const hasSD = groups.some(g => g.descriptive_statistics_version);
  return <Table caption="Biological replicate summaries · stored unweighted means" headers={['Condition', 'Metric', 'Mean', ...(hasSD ? ['Sample SD (percentage points)'] : []), 'Reportable / expected n', 'Minimum fraction', 'Maximum fraction', 'Median fraction', 'Sample points and availability']}>{groups.map((g,i) => <tr key={i}><th scope="row">{g.condition}</th><td>{metricLabel(g)}</td><td>{absent(g.mean_percentage)}</td>{hasSD && <td>{g.sample_sd_percentage?.replace('%', '') ?? 'Unavailable'}</td>}<td>{g.reportable_n} / {g.expected_n}</td><td>{absent(g.minimum)}</td><td>{absent(g.maximum)}</td><td>{absent(g.median)}</td><td><details><summary>Biological samples</summary><Fields values={g.points} caption="Stored sample fractions"/><Fields values={g.availability} caption="Sample availability"/></details></td></tr>)}</Table>;
}
function Nuclease({ detail }: { detail: NucleaseDetail }) {
  return <><Fields values={detail.window} caption="Selected window · 0-based inclusive, amplicon top strand"/>
    <Table caption="Exclusive biological classes · accepted aligned population" headers={['Class', 'Reads', 'Aligned denominator', 'Stored percentage']}>{detail.classes.map(c => <tr key={c.name}><th scope="row">{c.name}</th><td>{absent(c.numerator)}</td><td>{absent(c.denominator)}</td><td>{absent(c.percentage)}</td></tr>)}</Table>
    <Table caption="Overlapping metrics — do not sum" headers={['Metric', 'Reads', 'Aligned denominator', 'Stored percentage']}>{detail.overlapping.map(c => <tr key={c.name}><th scope="row">{c.name}</th><td>{absent(c.numerator)}</td><td>{absent(c.denominator)}</td><td>{absent(c.percentage)}</td></tr>)}</Table>
    <Table caption="Net indel size within quantification window" headers={['Net size (bp)', 'Bin reads', 'Indel-containing denominator', 'Stored percentage']}>{detail.bins.map(b => <tr key={b.net_size}><th scope="row">{b.net_size === '0' ? '0 · Net zero indel' : b.net_size}</th><td>{absent(b.numerator)}</td><td>{absent(b.denominator)}</td><td>{absent(b.percentage)}</td></tr>)}</Table>
    {!detail.bins.length && <p>No indel-containing reads for this distribution.</p>}</>;
}
export function Overview(p: Props) {
  const jade=JSON.parse(p.view.provenance?.find(f=>f.name==='jade')?.value||'null');
  const isStandardPE = p.view.mode === 'precise_edit' && (jade?!jade.exact:p.view.analysis_profile === 'standard');
  type Row={sample:string,run:string,status:string,numerator:string|null,denominator:string|null,percentage:string|null,execution:string,qc:string|null};
  const anchors:Row[]=JSON.parse(p.view.provenance?.find(f=>f.name==='individual_references')?.value||'[]');
  const primary = p.view.mode === 'precise_edit' ? 'target_crispresso_native_pe' : 'indel_fraction';
  const targetRows = p.view.observations.filter(o=>!o.routing_conditioned && o.copy_name===null && o.policy_id==null);
  const mainSeries = new Set(targetRows.filter(o=>o.metric_name===primary).map(o=>o.series_id));
  const rows = targetRows.filter(o=>o.sample_id===p.sample && o.metric_name===primary);
  const extra = targetRows.filter(o=>o.sample_id===p.sample && o.metric_name==='total_precise_pe');
  const catalog = (p.view.measurement_rows||[]).filter(r=>r.sample_id===p.sample);
  const warnings = [...new Set(catalog.filter(r=>r.population==='all_prepared_pairs' &&
    ((r.measurement==='Prepared read depth' && jade?.depth_warning!==false) || r.measurement==='Prime-edited reference fraction' ||
     r.measurement==='aligned_reads') && !['REPORTABLE','MEETS_MINIMUM'].includes(r.eligibility))
    .flatMap(r=>[r.eligibility,...r.reasons]))];
  const detail = p.view.nuclease.find(n => n.sample_id === p.sample);
  const roleSuffix = rows[0]?.sample_role && rows[0].sample_role !== 'experimental' ? ` (${rows[0].sample_role})` : '';
  return <><div className="section-heading"><h2>Overview</h2><p>Stored biological outcomes · equal-weight biological replicates</p></div>
    {p.view.pre_policy_archive && <p className="callout">Pre-policy historical archive (PRE_POLICY_ARCHIVE): stored summaries and contrasts predate explicit sample-role filtering and are displayed read-only as recorded.</p>}
    <h3>Selected sample · {rows[0]?.sample_name ?? p.sample}{roleSuffix}</h3>
    {!rows.length && <p className="callout">Missing primary result</p>}
    {!!warnings.length && <p className="callout">Check qualification and QC · {warnings.join(' · ')}</p>}
    <div className="metric-grid">{rows.map(o => <MetricCard key={o.observation_id} row={o} onDownload={p.onDownload}/>)}</div>
    {anchors.length>0&&<>
      <p>Each anchor uses all prepared pairs. These are separate observations. Never sum, average or interpret them as chromosome assignments.</p>
      <Table caption="Individual reference runs · all prepared pairs, never pooled" headers={['Reference','Numerator','Denominator','Native %','Status','Execution','QC']}>
        {anchors.filter(r=>r.sample===p.sample).map(r=><tr key={r.run}>
          <th>{r.run}</th><td>{r.numerator??'—'}</td><td>{r.denominator??'—'}</td>
          <td>{r.percentage??'—'}</td><td><Status value={r.status}/></td><td>{r.execution}</td><td>{r.qc??'—'}</td>
        </tr>)}
      </Table>
      {anchors.filter(r=>r.sample===p.sample).length>1&&<p>Full-length exact concordance is supplementary. A match does not establish chromosome origin. A mismatch does not establish an editing byproduct. Partial alignments and complex changes may be unassessable. Native counts are unchanged.</p>}
    </>}
    <Groups groups={p.view.groups.filter(g => mainSeries.has(g.series_id))}/>
    {isStandardPE && <p className="callout">{jade?'NOT_RUN · ':'Standard — CRISPResso2-based analysis. '}Independent Exact PE % · Not requested</p>}
    {!isStandardPE && !!extra.length && <section aria-label="Supplementary independent measurements">
      <p className="callout">Supplementary only. Exact intended PE and the CRISPResso Prime-edited reference fraction describe different populations and denominators. Neither metric is a lower bound for the other.</p>
      {extra.map(o => <MetricCard key={o.observation_id} row={o} onDownload={p.onDownload}/>)}
    </section>}
    <MeasurementCatalog rows={catalog} runs={(p.view.native_runs||[]).filter(v=>v.sample_id===p.sample)} onDownload={p.onDownload} standardProfile={isStandardPE}/>
    {detail && <Nuclease detail={detail}/>}
    <ScientificResults panels={(p.view.scientific_panels||[]).filter(v=>v.sample_id===p.sample)} onDownload={p.onDownload}/></>;
}
function Alleles(p: Props) {
  const [page,setPage]=useState<AllelePage | null>(null);const [offset,setOffset]=useState(0);
  useEffect(() => { setPage(null);let active=true;api<AllelePage>(`workspaces/${p.view.workspace_id}/alleles/${p.sample}?offset=${offset}&limit=20`).then(v=>{if(active)setPage(v)}).catch(e=>{if(active)p.onError(e)});return()=>{active=false}; },[p.view.workspace_id,p.sample,offset]);
  return <section><h4>Authoritative nuclease allele rows · window-aware events</h4>{!page ? <p role="status">Verifying allele source…</p> : <><Table caption={`Alleles · ${page.total} stored rows`} headers={['Reads','Class','Inserted bp','Deleted bp','Mutated bp','Net delta','Authoritative sequences']}>{page.items.map(a=><tr key={a.row_id}><td>{a.reads}</td><td>{a.product_class}</td><td>{a.inserted_bp}</td><td>{a.deleted_bp}</td><td>{a.mutated_bp}</td><td>{a.net_delta}</td><td><details><summary>Literal aligned / reference strings</summary><pre>{a.aligned_sequence}{'\n'}{a.reference_sequence}</pre><p>Original CRISPResso %Reads: {a.original_percentage}</p></details></td></tr>)}</Table><div className="pager"><button disabled={offset===0} onClick={()=>setOffset(offset-20)}>Previous allele page</button><span>Offset {offset} · {page.total} rows</span><button disabled={BigInt(offset+20)>=BigInt(page.total)} onClick={()=>setOffset(offset+20)}>Next allele page</button></div></>}</section>;
}
function PrimaryPESamples(p:Props & {query:string;status:string}) {
  // Join stored observations by biological sample and target. Never derive a fraction.
  const jade=JSON.parse(p.view.provenance?.find(f=>f.name==='jade')?.value||'null');
  const isStandard = jade?!jade.exact:p.view.analysis_profile === 'standard';
  const allPrimary=p.view.observations.filter(o=>!o.routing_conditioned&&o.copy_name===null&&['total_precise_pe','target_crispresso_native_pe'].includes(o.metric_name));
  const primary=allPrimary.filter(o=>o.biological_eligible!==false);
  const qcControls=allPrimary.filter(o=>o.biological_eligible===false);
  const keys=[...new Set(primary.map(o=>JSON.stringify([o.sample_id,o.target])))].sort();
  const qcKeys=[...new Set(qcControls.map(o=>JSON.stringify([o.sample_id,o.target])))].sort();
  function cell(values:Observation[]) {
    if(!values.length)return <span>Not available</span>;
    // Keep distinct policy/population observations explicit rather than selecting one silently.
    return values.map(o=><div key={o.observation_id}><strong>{absent(o.percentage)}</strong><p>{absent(o.numerator)} / {absent(o.denominator)}</p><Status value={o.reasons.includes('ADVANCED_ANALYSIS_NOT_REQUESTED')?'Not requested':o.status}/><p>{o.reasons.join(' · ')}</p>
      <ExactCoverage row={o}/><details><summary>Definition and population</summary><p>{o.definition}</p><p>Numerator: {o.numerator_label}</p><p>Denominator: {o.denominator_label}</p><p>Population: {o.population_scope} · {o.population_id}</p><SourceLink source={o.source} onDownload={p.onDownload}/></details></div>);
  }
  const colHeaders = isStandard ? [nativeLabel] : [nativeLabel, exactLabel];
  const metricOrder = isStandard ? ['target_crispresso_native_pe'] : ['target_crispresso_native_pe','total_precise_pe'];
  return <section aria-label="Primary biological metrics"><h3>Primary biological metrics</h3>
    <p>Reference assignment differs from Modified % and exact-product identity. {isStandard
      ? 'Independent Exact PE % · Not requested'
      : 'Independent fractions are supplementary and use only the eligible subset.'}</p>
    <Table caption="Primary PE metrics across biological samples" headers={['Sample / target','Editor / treatment','Dpi / biological replicate',...colHeaders]}>{keys.map(key=>{
      const [sample,target]=JSON.parse(key);const rows=primary.filter(o=>o.sample_id===sample&&o.target===target);const o=rows[0];
      if(!`${o.sample_name} ${o.sample_id} ${o.editor} ${o.treatment}`.toLowerCase().includes(p.query.toLowerCase())||(p.status!=='all'&&!rows.some(r=>r.status===p.status)))return null;
      return <tr key={key}><th scope="row">{o.sample_name}<small>{o.sample_id} · {target}{o.sample_role&&o.sample_role!=='experimental'?` · ${o.sample_role}`:''}</small></th><td>{o.editor} / {o.treatment}</td><td>{o.dpi} / {o.biological_replicate}</td>{metricOrder.map(m=><td key={m}>{cell(rows.filter(r=>r.metric_name===m))}</td>)}</tr>
    })}</Table>
    {qcKeys.length>0 && <Table caption="Non-biological control and technical QC samples (excluded from biological inference)" headers={['Sample / target','Sample role',...colHeaders]}>{qcKeys.map(key=>{
      const [sample,target]=JSON.parse(key);const rows=qcControls.filter(o=>o.sample_id===sample&&o.target===target);const o=rows[0];
      if(!`${o.sample_name} ${o.sample_id} ${o.sample_role}`.toLowerCase().includes(p.query.toLowerCase())||(p.status!=='all'&&!rows.some(r=>r.status===p.status)))return null;
      return <tr key={key}><th scope="row">{o.sample_name}<small>{o.sample_id} · {target}</small></th><td>{o.sample_role} (QC only)</td>{metricOrder.map(m=><td key={m}>{cell(rows.filter(r=>r.metric_name===m))}</td>)}</tr>
    })}</Table>}
  </section>;
}
export function Samples(p: Props) {
  const [query,setQuery]=useState('');const [status,setStatus]=useState('all');const [sort,setSort]=useState('sample');const [page,setPage]=useState(0);const [detail,setDetail]=useState<Observation|null>(null);const opener=useRef<HTMLButtonElement|null>(null);const close=useRef<HTMLButtonElement|null>(null);
  useEffect(()=>{setPage(0)},[query,status,sort,p.series]);
  useEffect(()=>{if(detail)close.current?.focus()},[detail]);
  const rows=p.view.observations.filter(o=>o.series_id===p.series && (status==='all'||o.status===status) && `${o.sample_name} ${o.sample_id} ${o.editor} ${o.treatment} ${o.reasons.join(' ')}`.toLowerCase().includes(query.toLowerCase())).sort((a,b)=>sort==='fraction' ? (a.fraction===null?1:b.fraction===null?-1:b.fraction-a.fraction)||a.sample_id.localeCompare(b.sample_id):a.sample_id.localeCompare(b.sample_id));
  const hide=()=>{setDetail(null);opener.current?.focus()};
  return <><h2>Samples</h2><div className="filters"><label>Filter samples<input value={query} onChange={e=>setQuery(e.target.value)}/></label><label>Status<select value={status} onChange={e=>setStatus(e.target.value)}><option value="all">All states</option>{['REPORTABLE','BLOCKED','NOT_ASSESSABLE'].map(s=><option key={s}>{s}</option>)}</select></label><label>Sort<select value={sort} onChange={e=>setSort(e.target.value)}><option value="sample">Stable sample ID</option><option value="fraction">Stored fraction · unavailable last</option></select></label></div>
    {p.view.mode==='precise_edit'&&<PrimaryPESamples {...p} query={query} status={status}/>}
    <h3>{p.view.mode==='precise_edit'?'Selected-series detail · advanced exploration':'Biological sample observations'}</h3>
    {rows[0]?.routing_conditioned&&<p className="callout">Copy-specific routed diagnostics: these values are conditional on confident copy routing, not equivalent top-level editing-efficiency estimates.</p>}
    <Table caption="Biological sample observations" headers={['Sample','Editor / treatment','Dpi / biological replicate','Stored percentage','Numerator / denominator','Status','Detail']}>{rows.slice(page*20,page*20+20).map(o=><tr key={o.observation_id}><th scope="row">{o.sample_name}<small>{o.sample_id}{o.sample_role&&o.sample_role!=='experimental'?` · ${o.sample_role}${o.biological_eligible===false?' (QC only)':''}`:''}</small></th><td>{o.editor} / {o.treatment}</td><td>{o.dpi} / {o.biological_replicate}</td><td>{absent(o.percentage)}</td><td>{absent(o.numerator)} / {absent(o.denominator)}</td><td><Status value={o.reasons.includes('ADVANCED_ANALYSIS_NOT_REQUESTED')?'Not requested':o.status}/>{o.reasons.join(' · ')}</td><td><button onClick={e=>{opener.current=e.currentTarget;setDetail(o)}}>Inspect {o.sample_name}</button></td></tr>)}</Table>
    <div className="pager"><button disabled={!page} onClick={()=>setPage(page-1)}>Previous samples</button><span>{rows.length} observations · page {page+1}</span><button disabled={(page+1)*20>=rows.length} onClick={()=>setPage(page+1)}>Next samples</button></div>
    {detail && <section className="detail-panel" role="region" aria-label="Sample detail" onKeyDown={e=>{if(e.key==='Escape')hide()}}><button ref={close} onClick={hide}>Close sample detail</button><h3>{detail.sample_name} · {detail.sample_id}</h3><MetricCard row={detail} onDownload={p.onDownload}/><Fields values={detail.evidence} caption="Stored metric count evidence"/>{p.view.mode==='indel_nuclease'&&<Alleles {...p} sample={detail.sample_id} key={detail.sample_id}/>}</section>}</>;
}
export function QC(p: Props) {
  const controls = p.view.observations.filter(o => o.sample_id === p.sample && o.biological_eligible != null && o.sample_role !== 'experimental');
  return <><h2>QC · named populations</h2>{controls.length > 0 && <Table caption="Control and technical sample QC" headers={['Sample', 'Role', 'Biological analysis', 'Metric', 'Copy', 'Status', 'Numerator / denominator', 'Percentage']}>{controls.map(o => <tr key={o.observation_id}><td>{o.sample_name}</td><td>{o.sample_role}</td><td>{o.biological_eligible ? 'Eligible' : 'Excluded'}</td><td>{metricLabel(o)}</td><td>{absent(o.copy_name)}</td><td>{o.status}</td><td>{absent(o.numerator)} / {absent(o.denominator)}</td><td>{absent(o.percentage)}</td></tr>)}</Table>}<p className="callout">{p.view.mode==='precise_edit'?'Prepared exact assessment, native CRISPResso and copy routing retain their backend-defined relationships. This is not a universal input → aligned → exact funnel.':p.view.contracts.includes('indel-nuclease-multicopy-v1')?'A combined-target read contributes once. Copy-specific results use reads with supported copy identity.':'Single-copy identity; no PE routing. Accepted aligned outcomes have four ordinary biological classes.'}</p><ScientificResults panels={(p.view.scientific_panels||[]).filter(v=>v.sample_id===p.sample)} onDownload={p.onDownload} qc/>{p.view.populations.filter(v=>v.sample_id===null||v.sample_id===p.sample).map((q,i)=><section className="panel" key={i}><h3>{q.name}</h3><p>{q.role}</p><Fields values={q.counts} caption="Exact stored population counts"/><SourceLink source={q.source} onDownload={p.onDownload}/></section>)}</>;
}
export function Statistics(p: Props) {
  const groups=p.view.groups.filter(g=>g.series_id===p.series);const contrasts=p.view.contrasts.filter(c=>c.series_id===p.series);
  return <><h2>Statistics</h2><p className="callout">Biological samples have equal weight. Sample SD uses n − 1 and requires two reportable replicates.</p>
    {p.view.pre_policy_archive && <p className="callout">Pre-policy historical archive (PRE_POLICY_ARCHIVE): stored summaries and contrasts predate explicit sample-role filtering and are displayed read-only as recorded.</p>}
    {p.view.minimum_biological_replicates != null && <p>Executed minimum: {p.view.minimum_biological_replicates} reportable samples per unpaired group or complete paired blocks.</p>}
    <Groups groups={groups}/>
    {!p.view.contrasts.length ? <p>Descriptive summaries only — no statistical tests requested.</p> : <><Table caption="Explicit contrasts · effect B − A" headers={['Contrast / family','A → B','Effect','p','q','Used / expected biological n (A; B)','Status','Design']}>{contrasts.map(c=><tr key={c.contrast_id}><th scope="row">{c.contrast_id}<small>{c.family}</small></th><td>{c.group_a} → {c.group_b}</td><td>{absent(c.effect)}</td><td>{absent(c.p)}</td><td>{absent(c.q)}</td><td>{c.used_a} / {c.expected_a}; {c.used_b} / {c.expected_b}</td><td><Status value={c.status}/>{c.reasons.join(' · ')}{c.minimum_p!=null&&<small>Min attainable p: {c.minimum_p}</small>}{(c.warnings||[]).length>0&&<small>{(c.warnings||[]).join(' · ')}</small>}</td><td><details><summary>{c.pairing_mode}</summary><p>Complete blocks: {c.blocks.join(', ')||'—'}</p><Fields values={c.exclusions} caption="Excluded blocks"/></details></td></tr>)}</Table>{!contrasts.length&&<p>No contrast was requested for this selected series.</p>}</>}</>;
}
export function Provenance(p: Props) {
  const detail=p.view.nuclease.find(n=>n.sample_id===p.sample);const [query,setQuery]=useState('');const [page,setPage]=useState(0);
  const artifacts=p.view.artifacts.filter(s=>s.name.toLowerCase().includes(query.toLowerCase()));
  return <><h2>Provenance</h2><p>Verified snapshot: <code>{p.view.snapshot_id}</code></p><p>Contracts: {p.view.contracts.join(' · ')}</p><Fields values={p.view.provenance} caption="Software, runtime and source identity"/>
    {detail&&<><details><summary>Qualified scientific configuration · backend-validated expected values</summary><Fields values={detail.expected_configuration} caption="Qualified scientific fields"/></details><details><summary>Actual resolved CRISPResso arguments</summary><Fields values={detail.resolved_configuration} caption="Recorded resolved arguments"/></details><Fields values={detail.window} caption="Stored selected window"/></>}
    <Table caption="Recorded stage execution / reuse" headers={['Stage','Status','Recorded action','Signature','Started / ended']}>{p.view.stages.map(s=><tr key={s.stage_id}><th scope="row">{s.label}<small>{s.stage_id}</small></th><td>{s.status}</td><td>{s.history}</td><td className="hash">{s.signature}</td><td>{s.started_at}<br/>{s.ended_at}</td></tr>)}</Table>
    <h3>Verified artifacts</h3><p>Native HTML: <strong>{p.view.native_html}</strong>. HTML and SVG files are downloads only.</p><label>Filter artifact names<input value={query} onChange={e=>{setQuery(e.target.value);setPage(0)}}/></label>
    <Table caption="Manifest-bound artifact inventory" headers={['Artifact','Bytes','SHA-256','Access']}>{artifacts.slice(page*20,page*20+20).map(s=><tr key={s.artifact_id}><th scope="row" className="literal">{s.name}</th><td>{s.size_bytes}</td><td className="hash">{s.sha256}</td><td>{s.downloadable?<button onClick={()=>p.onDownload(s)}>Download</button>:'Inventoried; download unavailable'}</td></tr>)}</Table><div className="pager"><button disabled={!page} onClick={()=>setPage(page-1)}>Previous artifacts</button><span>{artifacts.length} artifacts · page {page+1}</span><button disabled={(page+1)*20>=artifacts.length} onClick={()=>setPage(page+1)}>Next artifacts</button></div></>;
}
