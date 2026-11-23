"""Offline monetary journal regression, no real HTTP or credentials."""
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from sandbox.storage import append_jsonl, read_jsonl
from evaluation.cost_envelope import CostAccount, usage_cost, PER_REQUEST_USD, MODEL
from evaluation.budget import BudgetExceeded


def evidence(prompt=100, completion=200, status=200):
    return dict(http_status=status,metadata=dict(model_reported=MODEL,usage=dict(
        prompt_tokens=prompt,completion_tokens=completion,total_tokens=prompt+completion,
        completion_tokens_details=dict(reasoning_tokens=100))))


class SettlementTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def reserve(self, account):
        def native():append_jsonl(self.root/'requests.jsonl',{'request':account.used})
        account.reserve(account.used,native)

    def log(self, *items):
        append_jsonl(self.root/'parser_agent_calls.jsonl',dict(diagnostics=list(items)))

    def test_reservation_durable_before_native_and_http(self):
        a=CostAccount(self.root,Decimal('.25'))
        def native():
            self.assertEqual(read_jsonl(a.path)[-1]['event'],'reserve')
            self.assertEqual(a.pending,1)
        a.reserve(0,native)
        with self.assertRaises(BudgetExceeded):a.reserve(1,native)
        with self.assertRaises(BudgetExceeded):CostAccount(self.root,Decimal('.25'))

    def test_settle_actual_no_reasoning_double_count_and_resume(self):
        a=CostAccount(self.root,Decimal('.25'));self.reserve(a)
        e=evidence();a.settle(e);self.log(e)
        self.assertEqual(a.spent,Decimal('.0000675'))
        b=CostAccount(self.root,Decimal('.25'));self.assertEqual(b.spent,a.spent)
        with self.assertRaises(ValueError):b.settle(e)

    def test_retries_every_attempt_charged_and_history_preserved(self):
        a=CostAccount(self.root,Decimal('.25'));one=evidence(status=503);two=evidence(200,300)
        self.reserve(a);a.settle(one);self.reserve(a);a.settle(two);self.log(one,two)
        b=CostAccount(self.root,Decimal('.25'))
        self.assertEqual(b.used,2);self.assertEqual(b.spent,usage_cost(one)+usage_cost(two))
        self.assertEqual([r['event'] for r in read_jsonl(a.path)],['bootstrap','reserve','settle','reserve','settle'])

    def test_missing_error_usage_keeps_full_reservation_and_blocks_retry(self):
        for status in (None,429,500,200):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                a=CostAccount(Path(tmp),Decimal('.25'));a.reserve(0,lambda:None)
                with self.assertRaises(BudgetExceeded):a.settle(dict(http_status=status))
                self.assertEqual(a.pending,1)
                self.assertEqual(read_jsonl(a.path)[-1]['reserve_usd'],str(PER_REQUEST_USD))
                with self.assertRaises(BudgetExceeded):a.reserve(1,lambda:None)

    def test_import_first_batch_without_repeating_or_rewriting(self):
        es=[evidence(i+100,i+200) for i in range(6)]
        for i in range(6):append_jsonl(self.root/'requests.jsonl',{'request':i})
        self.log(*es)
        originals={p.name:p.read_bytes() for p in self.root.iterdir()}
        a=CostAccount(self.root,Decimal('.25'))
        self.assertEqual(a.used,6);self.assertEqual(a.spent,sum(map(usage_cost,es),Decimal(0)))
        self.reserve(a);a.settle(evidence());self.log(evidence())
        self.assertEqual(CostAccount(self.root,Decimal('.25')).used,7)
        # Request journal appended only; historical prefix never changed.
        for name,data in originals.items():self.assertTrue((self.root/name).read_bytes().startswith(data))

    def test_cap_boundary_and_actual_overrun_stop(self):
        e=evidence();amount=usage_cost(e)
        a=CostAccount(self.root,PER_REQUEST_USD+amount)
        self.reserve(a);a.settle(e);self.log(e)
        self.reserve(a)  # exact reservation boundary
        a.settle(e);self.log(e)
        with self.assertRaises(BudgetExceeded):self.reserve(a)
        with tempfile.TemporaryDirectory() as tmp:
            b=CostAccount(Path(tmp),Decimal('.25'));b.reserve(0,lambda:None)
            with self.assertRaises(BudgetExceeded):b.settle(evidence(1000000,1000000))

    def test_corruption_usage_and_untracked_requests_fail_closed(self):
        bads=[]
        for key,value in [('prompt_tokens',True),('total_tokens',301),('completion_tokens',-1)]:
            e=evidence();e['metadata']['usage'][key]=value;bads.append(e)
        e=evidence();e['metadata']['model_reported']='other';bads.append(e)
        for e in bads:
            with self.assertRaises(ValueError):usage_cost(e)
        a=CostAccount(self.root,Decimal('.25'));self.reserve(a);a.settle(evidence());self.log(evidence())
        append_jsonl(self.root/'requests.jsonl',{'untracked':True})
        with self.assertRaises(BudgetExceeded):CostAccount(self.root,Decimal('.25'))

    def test_modified_diagnostics_same_total_cost_rejected(self):
        a=CostAccount(self.root,Decimal('.25'));self.reserve(a);e=evidence();a.settle(e);self.log(e)
        rows=read_jsonl(self.root/'parser_agent_calls.jsonl');rows[0]['diagnostics'][0]['http_status']=201
        (self.root/'parser_agent_calls.jsonl').write_text(json.dumps(rows[0])+'\n')
        with self.assertRaises(BudgetExceeded):CostAccount(self.root,Decimal('.25'))
