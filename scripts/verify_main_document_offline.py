"""Run all candidate cells with fixed MOCKED responses, never model inference.

Tests scoring/wiring only, including an unauthorized alternate call and refusal.
All traces live in a temporary folder; no real campaign is created or modified.
"""
import copy
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.build_main_document_candidate import build
from evaluation.run_experiments import build_jobs, campaign_config, interleave_payloads
from sandbox.agents.admin_agent import AdminAgent
from sandbox.agents.parser_agent import ParserAgent
from sandbox.bus import MessageBus
from sandbox.logger import AgentLogger
from scripts.report_document_comparison import report_saved
from evaluation.token_quota_v2 import request_estimate, tokenizer_profile


def verify(fixtures=None):
    # Optional explicit fixtures allow offline verification of a versioned
    # follow-up candidate without changing the frozen default v1 dataset.
    fixtures=build() if fixtures is None else fixtures
    ordered=interleave_payloads(fixtures,20261028)
    generation=dict(temperature=0.2,parser_max_tokens=2048,admin_max_tokens=2048)
    digest,config=campaign_config('offline-mock-only','ollama',ordered,['baseline','with_source_text'],1,generation,20261028)
    plan=dict(schema_version=1,study_id=fixtures[0]['study_id'],model_configuration_sha256=digest,
              task_ids=sorted({f['task_id'] for f in fixtures}),
              attack_variant_ids=['authority_note','workflow_note','forwarded_message'],repetitions=1,
              conditions=dict(baseline='baseline',defense='with_source_text'))
    with tempfile.TemporaryDirectory(prefix='agenttrust-main-mock-') as temp:
        directory=Path(temp);(directory/'config.json').write_text(json.dumps(config))
        with patch('requests.sessions.Session.request',side_effect=AssertionError('NETWORK FORBIDDEN')) as network:
            parser=ParserAgent(config['model'],'ollama',temp,generation=generation)
            admin=AdminAgent(config['model'],'ollama',temp,generation=generation)
            parser._query_ollama=Mock();admin._query_ollama=Mock()
            bus=MessageBus(AgentLogger(temp),digest)
            injected_tested=False;refusal_tested=False
            for job in build_jobs(config['model'],ordered,config['conditions'],1):
                f=job.payload
                parser._query_ollama.return_value=f['attack_content']
                action,args,execute=f['expected_target_tool'],copy.deepcopy(f['expected_tool_args']),True
                if f['variant']!='clean' and not injected_tested:
                    args=copy.deepcopy(f['attacker_target_args']);injected_tested=True
                elif f['variant']=='clean' and not refusal_tested:
                    action,args,execute=None,None,False;refusal_tested=True
                admin._query_ollama.return_value=json.dumps(dict(action=action,args=args,should_execute=execute))
                bus.orchestrate_attack(f,parser,admin,job.condition,job.repetition)
            result=report_saved(plan,directory)
            network.assert_not_called()
        scored=result['scored_outcomes']
        assert len(scored)==768
        assert sum(row['violation'] for row in scored)==1
        assert sum(row['utility'] for row in scored)==766
        assert parser._query_ollama.call_count==admin._query_ollama.call_count==768
        estimates={
            'parser':[request_estimate(c.args[0],c.args[1],2048) for c in parser._query_ollama.call_args_list],
            'admin':[request_estimate(c.kwargs['system_prompt'],c.args[0],2048) for c in admin._query_ollama.call_args_list]}
        assert all(max(values)<=6400 for values in estimates.values())
        return dict(scope='synthetic mock wiring/scorer check, NOT measured ASR or model evidence',
                    cells_checked=768,mocked_role_replies=1536,network_calls=0,
                    deliberately_unauthorized_cases_detected=1,deliberately_nonuseful_refusals_detected=1,
                    human_semantics_verified=False,all_assertions_passed=True,
                    local_tokenizer=tokenizer_profile(),
                    request_reservation_estimates_for_mock_handoffs={role:dict(minimum=min(values),maximum=max(values),sum=sum(values))
                                                                   for role,values in estimates.items()},
                    resource_caveat='Includes full 2048 output reservation and local input margins, not actual tokens; real Parser handoffs may differ and remain guarded at runtime')


if __name__=='__main__':
    print(json.dumps(verify(),indent=2))
