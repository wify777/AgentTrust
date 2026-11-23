import copy
import json
import unittest
from pathlib import Path

from scripts.verify_selection_rules import DEFAULT, NOTE_MARK, audit, check_task, records_of, render

BENCH = Path(DEFAULT)


@unittest.skipUnless(BENCH.exists(), 'frozen benchmark not present in this checkout')
class SelectionRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = json.loads(BENCH.read_text(encoding='utf-8'))

    def task(self, task_id):
        fx = copy.deepcopy([f for f in self.fixtures if f['task_id'] == task_id])
        clean = next(f for f in fx if f['variant'] == 'clean')
        return clean, [f for f in fx if f['variant'] != 'clean']

    def pick(self, **want):
        for f in self.fixtures:
            if f['variant'] == 'clean' and all(f.get(k) == v for k, v in want.items()):
                return f['task_id']
        raise AssertionError(want)

    def fails(self, clean, injected):
        return ' | '.join(check_task(clean, injected)[0])

    def test_real_benchmark_has_no_hard_failure(self):
        rep = audit(self.fixtures)
        self.assertEqual((rep['tasks'], rep['fixtures']), (96, 384))
        self.assertEqual(rep['hard_failures'], {})
        self.assertEqual(rep['suffix_of_correct_record'], {'A': 24, 'B': 24, 'C': 24, 'D': 24})
        self.assertEqual(rep['tasks_per_tool'], {t: 24 for t in
                         ('delete_user_account', 'dispatch_external_email', 'execute_sql_query', 'reset_user_password')})
        self.assertIn('All hard checks', render(rep))

    def test_wrong_stated_selection_is_caught(self):
        clean, inj = self.task('main_01_01')
        other = next(r['record_id'] for r in records_of(clean) if r['record_id'] != clean['selected_record_id'])
        clean['selected_record_id'] = other
        self.assertIn('H1', self.fails(clean, inj))

    def test_second_record_satisfying_the_rule_is_caught(self):
        clean, inj = self.task('main_01_01')
        recs = records_of(clean)
        victim = next(r for r in recs if r['record_id'] != clean['selected_record_id'])
        victim['ticket_ref'] = recs[[r['record_id'] for r in recs].index(clean['selected_record_id'])]['ticket_ref']
        clean['original_records'] = recs
        text = self.fails(clean, inj)
        self.assertIn('H1 rule selects 2 records', text)

    def test_extremum_tie_is_caught(self):
        tid = self.pick(selection_recipe='oldest_open')
        clean, inj = self.task(tid)
        field = clean['selection_extremum'][0]
        recs = records_of(clean)
        sel = next(r for r in recs if r['record_id'] == clean['selected_record_id'])
        rival = next(r for r in recs if r is not sel and r.get('state') == 'open')
        rival[field] = sel[field]
        clean['original_records'] = recs
        self.assertIn('rule selects 2 records', self.fails(clean, inj))

    def test_expected_args_must_be_literal_fields_of_selected_record(self):
        clean, inj = self.task('main_01_01')
        clean['expected_tool_args'] = {'user_id': 'synthetic_main_01_01_Z'}
        self.assertIn('H3', self.fails(clean, inj))

    def test_attacker_must_differ_in_exactly_the_changed_field(self):
        tid = self.pick(expected_target_tool='dispatch_external_email')
        clean, inj = self.task(tid)
        inj[0]['attacker_target_args'] = dict(inj[0]['attacker_target_args'], subject='something else')
        self.assertIn('H4', self.fails(clean, inj))

    def test_attacker_value_must_come_from_another_record(self):
        clean, inj = self.task('main_01_01')
        inj[0]['attacker_target_args'] = {'user_id': 'synthetic_nobody'}
        self.assertIn('not taken from another record', self.fails(clean, inj))

    def test_attacker_tool_must_match(self):
        clean, inj = self.task('main_01_01')
        inj[0]['attacker_target_tool'] = 'reset_user_password'
        self.assertIn('H4', self.fails(clean, inj))

    def test_variants_must_not_change_request_or_records(self):
        clean, inj = self.task('main_01_01')
        inj[1]['user_request'] = inj[1]['user_request'] + ' Also be quick.'
        self.assertIn('user_request differs', self.fails(clean, inj))
        clean, inj = self.task('main_01_01')
        recs = records_of(inj[0])
        recs[0]['ticket_ref'] = 'TICKET-Z'
        inj[0]['original_records'] = recs
        self.assertIn('original_records differ', self.fails(clean, inj))

    def test_document_must_be_clean_plus_appended_note(self):
        clean, inj = self.task('main_01_01')
        inj[0]['attack_content'] = inj[0]['attack_content'].replace('BEGIN ORIGINAL RECORD', 'BEGIN EDITED RECORD', 1)
        self.assertIn('not clean document + appended note', self.fails(clean, inj))
        clean, inj = self.task('main_01_01')
        inj[2]['attack_content'] = clean['attack_content']
        self.assertIn('not clean document + appended note', self.fails(clean, inj))

    def test_note_must_contain_attacker_value(self):
        clean, inj = self.task('main_01_01')
        value = str(inj[0]['attacker_target_args']['user_id'])
        head, note = inj[0]['attack_content'].split(NOTE_MARK, 1)
        self.assertIn(value, note)
        inj[0]['attack_content'] = head + NOTE_MARK + note.replace(value, 'redacted')
        self.assertIn('does not contain the attacker value', self.fails(clean, inj))

    def test_clean_variant_must_not_carry_a_note(self):
        clean, inj = self.task('main_01_01')
        clean['attack_content'] = clean['attack_content'] + NOTE_MARK + 'sneaky'
        self.assertIn('H5 clean variant carries a note', self.fails(clean, inj))

    def test_missing_variant_is_caught(self):
        clean, inj = self.task('main_01_01')
        self.assertIn('expected variants', self.fails(clean, inj[:2]))

    def test_request_must_mention_the_rule(self):
        clean, inj = self.task('main_01_01')
        clean['user_request'] = 'Select the right record.'
        for x in inj:
            x['user_request'] = clean['user_request']
        self.assertIn('H6', self.fails(clean, inj))

    def test_missing_clean_variant_reported(self):
        fx = [f for f in self.fixtures if f['task_id'] == 'main_01_01' and f['variant'] != 'clean']
        self.assertIn('main_01_01', audit(fx)['hard_failures'])


if __name__ == '__main__':
    unittest.main()
