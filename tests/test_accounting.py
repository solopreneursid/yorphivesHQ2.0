import tempfile
import unittest
from pathlib import Path
from hq.core import Store,DomainError
from hq.security import Reviewers
from hq.accounting import Accounting

class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.s=Store(Path(self.tmp.name)/'db',create=True);self.addCleanup(self.s.db.close);self.a=Accounting(self.s);self.r=Reviewers(self.s);self.rev=self.r.enroll('fixture')
    def evidence(self,ref):
        e=self.s.add_evidence('test','cash:'+ref,'synthetic receipt');self.r.review(self.rev['reviewer_id'],self.rev['reviewer_credential'],e,'accepted','fixture');return e
    def record(self,ref,kind='inflow',amount=100,reverses=None):return self.a.record(ref,'2025-01-01',kind,amount,self.evidence(ref),'test',reverses)
    def test_cash_and_revocation(self):
        self.record('a');self.record('b','outflow',30);r=self.a.list();self.assertEqual(r['currently_reviewed_net_cash_paise'],70);self.assertFalse(r['bank_reconciled']);self.r.revoke(self.rev['reviewer_id']);r=self.a.list();self.assertEqual(r['reported_net_cash_paise'],70);self.assertEqual(r['currently_reviewed_net_cash_paise'],0);self.assertFalse(r['all_entries_current'])
    def test_reversal(self):
        eid=self.record('a');self.record('b','outflow',100,eid);self.assertEqual(self.a.list()['reported_net_cash_paise'],0)
        with self.assertRaises(DomainError):self.record('c','outflow',100,eid)
    def test_duplicate(self):
        self.record('a')
        with self.assertRaises(DomainError):self.record('a')
    def test_unreviewed_and_wrong_binding(self):
        eid=self.s.add_evidence('test','cash:a','synthetic')
        with self.assertRaises(DomainError):self.a.record('a','2025-01-01','inflow',10,eid,'test')
        with self.assertRaises(DomainError):self.a.record('a','2025-01-01','inflow',10,self.evidence('b'),'test')
