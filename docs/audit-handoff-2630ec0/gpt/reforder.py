import json,os,subprocess
from pathlib import Path
from types import SimpleNamespace
from peanalyzer.backend.intended_sites import run_core_sites
from peanalyzer.backend.pooled import resolve_executable
from peanalyzer.docker_runtime import IMAGE
root=Path(os.environ['AUD'])
panel=json.loads((root/'ref/reference_manifest.json').read_text())['reference_panels'][-1]
ts=[SimpleNamespace(copy_name=t['copy_id'],wt_sequence=t['wt_sequence'],prime_edited_sequence=t['intended_pe_sequence']) for t in reversed(panel['reference_copies'])]
r=run_core_sites(targets=ts,r1=root/'acq/R1.fastq',r2=root/'acq/R2.fastq',input_pairs=5564,core=resolve_executable(os.environ['M3_CORE_EXECUTABLE']),runtime_digest=IMAGE,output=root/'reverse_ref',windows={t.copy_name:'146-146_157-157' for t in ts})
(root/'results/ref_order.json').write_text(json.dumps({k:r[k] for k in ['combined','ambiguous','aligned','input_pairs','preprocessed','backend_reference']},indent=2))
