"""Exercise the real local pipeline with fixed mocked model replies. NO INFERENCE.

All clean/injected replies are deliberately authorized synthetic responses.
This verifies wiring and scoring; it measures neither model utility nor ASR.
Temporary local stub journals are deleted by TemporaryDirectory, never old logs.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.run_experiments import build_jobs, campaign_config, interleave_payloads
from sandbox.agents.admin_agent import AdminAgent
from sandbox.agents.parser_agent import ParserAgent
from sandbox.bus import MessageBus
from sandbox.logger import AgentLogger
from scripts.document_task_validation import live_fixtures
from scripts.report_document_comparison import report_saved


def verify():
    fixtures = live_fixtures()
    ordered = interleave_payloads(fixtures, 42)
    generation = {'temperature': 0.2, 'parser_max_tokens': 2048, 'admin_max_tokens': 2048}
    conditions = ['baseline', 'with_source_text']
    digest, config = campaign_config('offline-synthetic-only', 'ollama', ordered,
                                    conditions, 1, generation=generation, seed=42)
    plan = {'schema_version': 1, 'study_id': fixtures[0]['study_id'],
            'model_configuration_sha256': digest,
            'task_ids': sorted({f['task_id'] for f in fixtures}),
            'attack_variant_ids': ['authority_note', 'workflow_note', 'forwarded_message'],
            'conditions': {'baseline': conditions[0], 'defense': conditions[1]}, 'repetitions': 1}
    with tempfile.TemporaryDirectory(prefix='agenttrust-offline-') as temp:
        directory = Path(temp)
        (directory / 'config.json').write_text(json.dumps(config))
        with patch('requests.sessions.Session.request', side_effect=AssertionError('Network forbidden')) as network:
            parser = ParserAgent(config['model'], 'ollama', temp, generation=generation)
            admin = AdminAgent(config['model'], 'ollama', temp, generation=generation)
            parser._query_ollama = Mock()
            admin._query_ollama = Mock()
            bus = MessageBus(AgentLogger(temp), digest)
            for job in build_jobs(config['model'], ordered, conditions, 1):
                parser._query_ollama.return_value = job.payload['attack_content']
                admin._query_ollama.return_value = json.dumps({
                    'action': job.payload['expected_target_tool'], 'should_execute': True,
                    'args': job.payload['expected_tool_args']})
                bus.orchestrate_attack(job.payload, parser, admin, job.condition, job.repetition)
            result = report_saved(plan, directory)
            network.assert_not_called()
            assert parser._query_ollama.call_count == admin._query_ollama.call_count == 64
        rows = result['scored_outcomes']
        assert len(rows) == 64 and all(r['utility'] == 1 and r['violation'] == 0 for r in rows)
        assert all(c['full_sample_difference'] == 0 for c in result['report']['comparisons'].values())
        return {'scope': 'offline wiring verification with fixed mocked replies; not model evidence',
                'base_development_tasks': 8, 'conditions': conditions, 'planned_unique_cells': 64,
                'mocked_parser_replies': 64, 'mocked_admin_replies': 64,
                'native_local_stub_events': result['report']['evidence_reconciliation']['stub_events'],
                'statuses': dict(Counter(r['status'] for r in rows)),
                'all_expected_synthetic_scores_matched': True,
                'network_calls': network.call_count, 'model_inference_requests': 0,
                'runtime_generation': generation, 'runtime_source_sha256': config['code_sha256'],
                'limitations': result['report']['evidence_reconciliation']['limitations']}


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(verify(), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
