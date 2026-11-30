"""Populated PCR negative control in a declared treatment's sample inventory."""
import csv,json,os
from pathlib import Path
from m8_fixtures import fixture
from m7_fixtures import write_csv
from peanalyzer.workflow import execute_workflow,verify_workflow_output
root=Path(os.environ['AUD']); d=root/'control_workflow'
o=fixture(d/'inputs',[[('WT',9),('deletion',1)],[('WT',10),('deletion',90)],[('WT',8),('deletion',2)],[('WT',7),('deletion',3)]])
rows=list(csv.DictReader(o['samples'].open()))
for row in rows:row['sample_role']='negative_control' if row['barcode_id']=='bc002' else 'experimental'
write_csv(o['samples'],list(rows[0]),rows)
o['crispresso']=os.environ['M3_CORE_EXECUTABLE']
o['contrasts']=d/'inputs/contrasts.yaml'
execute_workflow(**o);verify_workflow_output(o['output'])
stats=json.loads((o['output']/'statistics/result.json').read_text())
g=next(g for g in stats['group_summaries'] if g['metric_name']=='indel_fraction' and g['condition']['treatment']=='A')
(root/'results/control_workflow.json').write_text(json.dumps(dict(group=g,contrasts=stats['contrasts'],verified=True),indent=2))
