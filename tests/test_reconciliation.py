import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from hq.core import Store, DomainError, canonical
from hq.security import Reviewers
from hq.reconciliation import reconcile, validate


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.s=Store(Path(tmp.name)/'db',create=True); self.addCleanup(self.s.db.close)
        self.rev=Reviewers(self.s).enroll('account reviewer')
        self.statement={'currency':'INR','start':'2026-01-01','end':'2026-01-31','rows':[{'reference':'ABC','day':'2026-01-02','direction':'inflow','paise':100}]}
    def evidence(self,source,observation):
        eid=self.s.add_evidence('owner',source,observation)
        rid=Reviewers(self.s).review(self.rev['reviewer_id'],self.rev['reviewer_credential'],eid,'accepted','fixture')
        return eid,rid
    def bank(self):
        raw=canonical(self.statement)
        return self.evidence('bank-statement:'+sha256(raw.encode()).hexdigest(),raw)[0]
    def entry(self,paise=100):
        eid,rid=self.evidence('cash:ABC','fixture receipt')
        with self.s.transaction():
            self.s.append('cash_entry','fixture',{'reference':'ABC','day':'2026-01-02','direction':'inflow','paise':paise,'evidence_id':eid,'review_id':rid})
        return eid
    def test_match_no_independent_bank_claim(self):
        self.entry(); e=self.bank(); before=self.s.verify()
        result=reconcile(self.s,self.statement,e)
        self.assertEqual(result['state'],'supplied_statement_matches'); self.assertFalse(result['bank_independently_verified']); self.assertEqual(before,self.s.verify())
    def test_amount_mismatch(self):
        self.entry(101); result=reconcile(self.s,self.statement,self.bank()); self.assertEqual(result['mismatched_references'],['abc'])
    def test_missing_ledger(self):
        self.assertEqual(reconcile(self.s,self.statement,self.bank())['missing_from_ledger'],['abc'])
    def test_stale_receipt(self):
        eid=self.entry(); bank=self.bank(); Reviewers(self.s).review(self.rev['reviewer_id'],self.rev['reviewer_credential'],eid,'rejected','fixture changed')
        self.assertEqual(reconcile(self.s,self.statement,bank)['stale_ledger_references'],['abc'])
    def test_modified_statement_and_revoked_review(self):
        e=self.bank(); self.statement['rows'][0]['paise']=200
        with self.assertRaises(DomainError): reconcile(self.s,self.statement,e)
        self.statement['rows'][0]['paise']=100; Reviewers(self.s).revoke(self.rev['reviewer_id'])
        with self.assertRaises(DomainError): reconcile(self.s,self.statement,e)
    def test_duplicate_and_bool(self):
        self.statement['rows'].append(dict(self.statement['rows'][0]))
        with self.assertRaises(DomainError): validate(self.statement)
        self.statement['rows'].pop(); self.statement['rows'][0]['paise']=True
        with self.assertRaises(DomainError): validate(self.statement)

if __name__=='__main__': unittest.main()
