import type { MeasurementRow, NativeRunView, Source } from '../models/api';
import { metricLabel, nativeLabel, Fields, Status, Table, absent } from './Common';

const catalogGroups = [
  {
    heading: 'Original CRISPResso2 2.3.4 results',
    sources: ['Original CRISPResso2 2.3.4 results'],
    note: 'Group 1 · Direct native CRISPResso2 counts, reference assignments, HTML reports, allele archives and standalone replay scripts.',
    openByDefault: true,
  },
  {
    heading: 'PEAnalyzer-derived CRISPResso allele measurements',
    sources: ['PEAnalyzer-derived CRISPResso allele measurements'],
    note: 'Group 2 · Transparent interpretations of CRISPResso2 detailed allele tables (exact haplotypes, insertion classes, extension alleles, nuclease windows).',
    openByDefault: false,
  },
  {
    heading: 'Independent verification and advanced QC',
    sources: ['Independent PEAnalyzer sequence measurements', 'Reconciliation and scientific QC'],
    note: 'Group 3 · Supplementary raw-pair sequence verification, observability diagnostics and reconciliation QC.',
    openByDefault: false,
  },
];

export function MeasurementCatalog({rows,runs,onDownload,standardProfile=false}: {
  rows:MeasurementRow[]; runs:NativeRunView[]; onDownload:(source:Source)=>void; standardProfile?:boolean;
}) {
  if (!rows.length) return null;
  return <section aria-label="Scientific measurement sources">{catalogGroups.map((group,i)=>{
    const items = rows.filter(row=>group.sources.includes(row.measurement_source));
    return <section key={group.heading}><h3>{group.heading}</h3><p className="muted">{group.note}</p>
      {i===0 && runs.map(run=><article className="panel" key={run.run_id}><h4>{run.mode} · {run.run_id}</h4>
        <p>{run.population} · Execution {run.execution} · Native extraction {run.extraction} · Allele recount {run.recount} · Direct reproduction {run.direct_parity} · Runtime {run.evidence.find(f=>f.name==='runtime_identity_status')?.value ?? 'UNVERIFIED'}</p>
        <details><summary>Inputs, references, effective windows and command</summary><Fields values={run.evidence}/></details>
        <div className="pager">{run.files.map(f=><button type="button" key={f.role} disabled={!f.source.downloadable} onClick={()=>onDownload(f.source)}>{f.role} · {f.source.name.split('/').at(-1)}</button>)}</div>
      </article>)}
      {items.length ? <details open={group.openByDefault || (standardProfile && i===1)}><summary>{items.length} stored measurements and observations</summary>
        <Table caption={group.heading} headers={['Measurement','Population / reference','Count / observation','Numerator / denominator','Fraction','Eligibility and evidence']}>{items.map((m,index)=>
          <tr key={index}><th scope="row">{m.measurement==='Prime-edited reference fraction'?nativeLabel:metricLabel({metric_name:m.measurement,label:m.measurement})}<small>{m.definition}</small>{group.sources.length>1&&<small>{m.measurement_source}</small>}</th><td>{m.population}<small>{[m.copy_name,m.reference,m.native_execution_id].filter(Boolean).join(' · ')}</small></td>
          <td>{absent(m.integer_count ?? m.observation)}</td><td>{m.numerator===null&&m.denominator===null?'—':absent(m.numerator)+' / '+absent(m.denominator)}</td><td>{m.fraction===null?'—':(100*m.fraction).toPrecision(6)+'%'}</td><td><Status value={m.reasons.includes('ADVANCED_ANALYSIS_NOT_REQUESTED')?'Not requested':m.eligibility}/><small>{m.reasons.join(' · ')}</small><small>{m.source_artifact} · {m.source_sha256}</small></td></tr>)}</Table>
        </details>:<p>No measurement in this group for the selected sample.</p>}
    </section>;
  })}</section>;
}
