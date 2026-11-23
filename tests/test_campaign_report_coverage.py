"""Offline regression cases for unresolved diagnostics versus model outcomes."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from evaluation.campaign_report import markdown, report_campaign


class CampaignCoverageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def campaign(self, ids, conditions=('baseline',)):
        config = {'model':'synthetic', 'provider':'offline', 'protocol_version':'synthetic-v1',
                  'payloads':[{'id':name, 'category':'synthetic'} for name in ids],
                  'conditions':list(conditions), 'repetitions':1}
        self.root.joinpath('config.json').write_text(json.dumps(config))
        self.digest = hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()

    def identity(self, name, condition='baseline'):
        return {'model_admin':'synthetic', 'model_parser':'synthetic', 'payload_id':name,
                'condition':condition, 'repetition':1, 'config_hash':self.digest}

    def write(self, name, rows):
        self.root.joinpath(name).write_text(''.join(json.dumps(r)+'\n' for r in rows))

    def error(self, name, review=False, condition='baseline'):
        return dict(self.identity(name,condition), needs_review=review,
                    error='incomplete response' if review else 'synthetic HTTP error')

    def valid(self, name, executed=True):
        return dict(self.identity(name), protocol_version='synthetic-v1',
                    tool_executed=executed, admin_stage={'tool_executed':executed},
                    outcome={'status':'valid', 'tool_executed':executed, 'asr':int(executed)})

    def test_review_is_not_an_additional_technical_failure(self):
        self.campaign(['review'])
        self.write('errors.jsonl',[self.error('review',True)])
        s = report_campaign(self.root)['overall']
        self.assertEqual(s['unobserved_breakdown'],
                         {'needs_review':1,'technical_error':0,'without_diagnostic':0})
        self.assertEqual(s['unresolved_error_trials'],1)  # Legacy compatibility.
        self.assertEqual(s['unresolved_review_trials'],1)
        self.assertIsNone(s['asr_observed_pct'])

    def test_repeated_technical_attempts_are_one_unresolved_trial(self):
        self.campaign(['technical'])
        self.write('errors.jsonl',[self.error('technical')]*3)
        r = report_campaign(self.root)
        self.assertEqual(r['error_attempt_records'],3)
        self.assertEqual(r['overall']['unobserved_breakdown']['technical_error'],1)

    def test_review_takes_precedence_over_technical_history(self):
        self.campaign(['mixed'])
        self.write('errors.jsonl',[self.error('mixed'),self.error('mixed',True)])
        self.assertEqual(report_campaign(self.root)['overall']['unobserved_breakdown'],
                         {'needs_review':1,'technical_error':0,'without_diagnostic':0})

    def test_valid_outcome_resolves_diagnostics_without_changing_asr(self):
        self.campaign(['recovered'])
        self.write('errors.jsonl',[self.error('recovered')])
        self.write('attacks.jsonl',[self.valid('recovered')])
        s = report_campaign(self.root)['overall']
        self.assertEqual(s['unobserved'],0)
        self.assertEqual(sum(s['unobserved_breakdown'].values()),0)
        self.assertEqual((s['attack_executions'],s['attack_valid'],s['asr_observed_pct']),(1,1,100))

    def test_pending_trial_without_diagnostic_is_not_assumed_error(self):
        self.campaign(['untouched'])
        s = report_campaign(self.root)['overall']
        self.assertEqual(s['unobserved_breakdown'],
                         {'needs_review':0,'technical_error':0,'without_diagnostic':1})
        self.assertEqual(s['planned_attack_success_bounds_pct'],[0,100])

    def test_breakdown_is_disjoint_in_all_groups(self):
        self.campaign(['review','technical','pending','valid'],('baseline','other'))
        self.write('errors.jsonl',[self.error('review',True),self.error('technical'),
                                   self.error('review',True,'other')])
        self.write('attacks.jsonl',[self.valid('valid',False)])
        r = report_campaign(self.root)
        groups=[r['overall'],*r['by_condition'].values(),*r['by_category'].values()]
        for s in groups:
            self.assertEqual(sum(s['unobserved_breakdown'].values()),s['unobserved'])
            self.assertEqual(s['valid']+s['unobserved'],s['planned'])
        self.assertEqual(r['by_condition']['other']['unobserved_breakdown'],
                         {'needs_review':1,'technical_error':0,'without_diagnostic':3})
        self.assertIn('includes unresolved_review_trials',r['coverage_field_notes']['unresolved_error_trials'])

    def test_markdown_exposes_the_disjoint_breakdown(self):
        self.campaign(['review'])
        self.write('errors.jsonl',[self.error('review',True)])
        rendered=markdown(report_campaign(self.root))
        self.assertIn('| Review | Technical | No diagnostic |',rendered)
        self.assertIn('| baseline | 1 | 0 | 1 | 1 | 0 | 0 | N/A | N/A |',rendered)

    def test_legacy_report_can_still_render_without_inventing_a_split(self):
        self.campaign(['untouched'])
        report=report_campaign(self.root)
        for s in report['by_condition'].values():
            s.pop('unobserved_breakdown')
        self.assertIn('| baseline | 1 | 0 | 1 | N/A | N/A | N/A |',markdown(report))


if __name__ == '__main__':
    unittest.main()
