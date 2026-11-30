"""Standard (CRISPResso-native) vs advanced workflow profile at the stage level.

Like ``test_m7``, the backend runner is replaced by offline M4 collection over
the workflow's own verified stages; no CRISPResso is executed here.
"""
import json
from pathlib import Path

import pytest

from m7_fixtures import fixture
from peanalyzer import workflow as w
from peanalyzer.metrics import collect_metrics
from peanalyzer.workflow_models import Plan, StageManifest
from peanalyzer.workflow_storage import WorkflowError


@pytest.fixture
def case(tmp_path, monkeypatch):
    options = fixture(tmp_path / 'inputs', samples=2, reads=2)
    core = tmp_path / 'CRISPResso'
    core.write_text('#!/bin/sh\nprintf "CRISPResso 2.3.4\\n"\n'); core.chmod(0o755)
    options['crispresso'] = str(core)
    calls = []
    def metrics(**kwargs):
        calls.append({k: v for k, v in kwargs.items() if k in ('routing_root', 'analysis_profile')})
        output = Path(kwargs.pop('output')); output.mkdir(parents=True)
        kwargs.pop('core')
        result = collect_metrics(**kwargs, comparator_root=output / 'comparator')
        (output / 'result.json').write_text(result.model_dump_json(indent=2) + '\n')
        (output / 'execution_failures.json').write_text('{}\n')
        return result
    monkeypatch.setattr(w, 'run_metrics', metrics)
    return options, calls


def plan(options):
    return w.load(options['output'] / 'workflow/plan.json', Plan)


def manifests(options, kind):
    p = plan(options)
    return [(n, w.load(options['output'] / w.stage_manifest_path(n), StageManifest)) for n in p.nodes if n.stage_kind == kind]


def test_default_plan_identity_is_unchanged(case, tmp_path):
    options, _ = case
    implicit = w.build_workflow_plan(**options)
    explicit = w.build_workflow_plan(**options, analysis_profile='advanced')
    assert implicit == explicit and 'analysis_profile' not in implicit.normalized_options
    standard = w.build_workflow_plan(**options, analysis_profile='standard')
    assert standard.normalized_options['analysis_profile'] == 'standard'
    assert standard != implicit


def test_standard_profile_workflow_never_routes(case, monkeypatch):
    options, calls = case
    monkeypatch.setattr(w, 'route_analysis', lambda *a, **k: pytest.fail('standard profile must not route'))
    w.execute_workflow(**options, analysis_profile='standard')
    routes = manifests(options, 'routing')
    assert routes and all(m.status == 'SKIPPED_SCIENTIFIC_GATE' for _, m in routes)
    assert all(m.reason_codes == ['ADVANCED_ANALYSIS_NOT_REQUESTED'] for _, m in routes)
    for node, _ in routes:
        gate = json.loads((options['output'] / node.output_path / 'profile_gate.json').read_text())
        assert gate['analysis_profile'] == 'standard' and 'copy_routing' in gate['not_executed']
        assert not (options['output'] / node.output_path / 'scientific_gate.json').exists()
    assert calls and all(c == {'routing_root': None, 'analysis_profile': 'standard'} for c in calls)
    for node, _ in manifests(options, 'metrics'):
        result = json.loads((options['output'] / node.output_path / 'result.json').read_text())
        assert result['anchor_evidence']['analysis_profile'] == 'standard'
        assert result['target_metrics']['total_precise_pe']['reason_codes'] == ['ADVANCED_ANALYSIS_NOT_REQUESTED']
        assert not (options['output'] / node.output_path / 'intended_sites.json').exists()
        params = json.loads((options['output'] / w.stage_manifest_path(node)).read_text())
        assert 'analysis_profile' in json.dumps(params)
    w.verify_workflow_output(options['output'])


def test_advanced_profile_workflow_routes(case):
    options, calls = case
    w.execute_workflow(**options)
    assert all(m.status == 'COMPLETED' for _, m in manifests(options, 'routing'))
    assert calls and all('analysis_profile' not in c and c['routing_root'] is not None for c in calls)
    w.verify_workflow_output(options['output'])


def test_standard_profile_rejects_tolerance_policies(case):
    options, _ = case
    with pytest.raises(WorkflowError) as raised:
        w.build_workflow_plan(**options, analysis_profile='standard',
                              tolerance_policies=options['samples'].parent / 'policies.json')
    assert raised.value.code == 'INVALID_OPTIONS'
    with pytest.raises(WorkflowError):
        w.build_workflow_plan(**options, analysis_profile='minimal')


def test_profile_mismatch_between_plan_and_result_is_rejected(case):
    options, _ = case
    w.execute_workflow(**options, analysis_profile='standard')
    p = plan(options)
    node = next(n for n in p.nodes if n.stage_kind == 'metrics')
    path = options['output'] / node.output_path / 'result.json'
    result = json.loads(path.read_text())
    del result['anchor_evidence']['analysis_profile']
    path.write_text(json.dumps(result, indent=2) + '\n')
    with pytest.raises(WorkflowError):
        w.verify_workflow_output(options['output'])
    with pytest.raises(WorkflowError) as raised:
        w.validate_stage(p, node, 'COMPLETED')
    assert raised.value.code == 'METRICS_PROFILE_MISMATCH'


def test_cli_exposes_profile(capsys):
    from peanalyzer import cli
    for command in ('run', 'analyze'):
        with pytest.raises(SystemExit):
            cli.main([command, '--help'])
        text = capsys.readouterr().out
        assert '--analysis-profile {advanced,standard}' in text
