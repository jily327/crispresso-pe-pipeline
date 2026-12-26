import type {DraftContent} from '../models/setup';

const descriptions = {
  direct:'Native CRISPResso2 measurements with optional supplementary analyses.',
  standard:'Native measurements with supplementary analyses and transparent QC warnings.',
  strict:'Legacy strict qualification and reporting policy.',
};
type Mode = keyof typeof descriptions;
const rules = [
  ['extension_policy','PegRNA extension mismatch','An incompatible reference cannot be quantified.'],
  ['consistency_policy','Cross-reference inconsistency','Inconsistent runs are never pooled or averaged.'],
  ['ambiguity_policy','Reference alignment ambiguity','Results requiring an uncertain coordinate map remain withheld.']
] as const;
export const recommended = {
  chromosome:null, exact:null, cache:true, depth_warning:true, auto_orientation:true,
  background_control:null, extension_policy:null, consistency_policy:null, ambiguity_policy:null
};
export function policySummary(p:{mode:Mode,chromosome:boolean,exact:boolean},pe:boolean) {
  const title=p.mode[0].toUpperCase()+p.mode.slice(1);
  return 'JADE '+title+' · '+descriptions[p.mode]+' Chromosome analysis '+(p.chromosome?'ON':'OFF')+
    (pe?' · Independent Exact PE '+(p.exact?'ON':'OFF'):'');
}
export function draftSummary(c:DraftContent) {
  const mode=c.qc_mode??'standard';
  const pe=c.analysis_mode==='precise_edit';
  return policySummary({mode,chromosome:(pe||c.targets.length>1)&&(c.chromosome??mode!=='direct'),
    exact:pe&&(c.exact??mode!=='direct')},pe);
}
export function Advanced({c,edit}:{c:DraftContent,edit:(c:DraftContent)=>void}) {
  const strict=c.qc_mode==='strict',pe=c.analysis_mode==='precise_edit';
  const def=strict?'strict':'preserve';
  const toggles=[
    ['chromosome','Chromosome-specific analysis','Use routed copies separately from whole-input reference runs.'],
    ['exact','Independent Exact PE','Compute eligible exact products separately from native counts.'],
    ['auto_orientation','Automatic strand orientation','When off, a required strand conversion stops validation.'],
    ['depth_warning','Minimum depth warning','Affects the summary advisory only. Underlying QC is retained.'],
    ['cache','Reuse verified calculations','Reuse geometry, verified record checks and sample-local alignment coordinates. File hashes and per-read quality checks always run.']
  ] as const;
  return <details className="advanced"><summary>Advanced settings</summary>
    <button type="button" onClick={()=>edit({...c,...recommended,qc_mode:'standard',workers:2})}>Restore recommended defaults</button>
    <p>Locked integrity checks protect all samples and cannot be disabled.</p>
    <label><input type="checkbox" disabled checked readOnly/> FASTQ integrity, paired IDs, barcode and sample identity, backend integrity and count reconciliation</label>
    {toggles.map(([key,title,note])=>{
      if(!pe&&(key==='exact'||key==='auto_orientation'||(key==='chromosome'&&c.targets.length<2)))return null;
      const checked=c[key]??c.qc_mode!=='direct';
      return <div key={key}><label><input type="checkbox" disabled={strict&&key!=='cache'} checked={checked}
        onChange={e=>edit({...c,[key]:e.target.checked})}/>{title}</label>
        <small>{!checked&&<strong>Changed · </strong>}{note}</small></div>;
    })}
    {pe&&rules.map(([key,title,note])=><div key={key}>
      <label>{title}<select value={c[key]??def} disabled={strict}
        onChange={e=>edit({...c,[key]:e.target.value})}>
        <option value="preserve">Preserve valid observations with warnings</option>
        <option value="strict">Withhold affected individual percentages</option>
      </select></label>
      <small>{(c[key]??def)!=='preserve'&&<strong>Changed · </strong>}{note} Raw counts remain available.</small>
    </div>)}
    <label>Background correction · biological negative control ID (optional)<input value={c.background_control??''} onChange={e=>edit({...c,background_control:e.target.value||null})}/></label>
    <small>{c.background_control&&<strong>Changed · </strong>}Excel displays raw minus matched control separately. Negative differences are retained. Leave blank to disable.</small>
  </details>;
}
