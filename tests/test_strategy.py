import tempfile
from pathlib import Path
import unittest
from hq.core import Store, DomainError
from hq.security import Reviewers
from hq.strategy import Strategy, DIMENSIONS

class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name)/'hq.sqlite3',create=True)
        self.addCleanup(self.store.db.close)
        self.s = Strategy(self.store)
        self.r = Reviewers(self.store)
        self.reviewer = self.r.enroll('evidence reviewer')
        self.critic = self.r.enroll('strategic critic')
        self.eids = [self.store.add_evidence('collector','fixture:'+d,'synthetic test '+d) for d in DIMENSIONS]
    def propose(self, dimensions=None, **kw):
        return self.s.propose(title='Synthetic hypothesis',customer='fixture customer',problem='fixture problem',approach='test solution',counterargument='no market',validation='interview prospective buyers',dimensions=dimensions if dimensions is not None else dict(zip(DIMENSIONS,[[e] for e in self.eids])),**kw)
    def review(self):
        for eid in self.eids:
            self.r.review(self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],eid,'accepted','fixture review')
    def critique(self,oid,verdict='advance'):
        return self.s.critique(self.critic['reviewer_id'],self.critic['reviewer_credential'],oid,verdict,'fixture critique')
    def test_empty_and_unknown(self):
        self.assertEqual(self.s.list(),[])
        with self.assertRaises(DomainError): self.propose({})
        with self.assertRaises(DomainError): self.propose(dict.fromkeys(DIMENSIONS,['missing']))
        self.assertEqual(self.s.list(),[])
    def test_missing_evidence(self):
        oid=self.propose(dict.fromkeys(DIMENSIONS,[]))
        self.assertEqual(len(self.s.list()[0]['gaps']),5)
        with self.assertRaises(DomainError): self.critique(oid)
        self.critique(oid,'revise')
        self.assertNotEqual(self.s.list()[0]['state'],'founder_review_candidate')
    def test_operator_review_not_sufficient(self):
        for eid in self.eids: self.store.review('operator',eid,'accepted','fixture')
        oid=self.propose()
        with self.assertRaises(DomainError): self.critique(oid)
    def test_candidate_no_authority(self):
        self.review(); oid=self.propose()
        self.assertEqual(self.s.list()[0]['state'],'critical_review_required')
        with self.assertRaises(DomainError): self.s.critique(self.critic['reviewer_id'],'invalid',oid,'advance','fixture')
        with self.assertRaises(DomainError): self.s.critique(self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],oid,'advance','fixture')
        self.critique(oid)
        p=self.s.list()[0]
        self.assertEqual(p['state'],'founder_review_candidate')
        self.assertEqual(p['authorization'],'none'); self.assertFalse(p['independence_verified'])
    def test_changed_review_invalidates_candidate(self):
        self.review(); oid=self.propose(); self.critique(oid)
        self.r.review(self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],self.eids[0],'accepted','changed review')
        self.assertEqual(self.s.list()[0]['state'],'reassessment_required')
        new=self.propose(supersedes=oid); self.critique(new)
        self.assertEqual([p['state'] for p in self.s.list()],['superseded','founder_review_candidate'])
        with self.assertRaises(DomainError): self.critique(oid)
        with self.assertRaises(DomainError): self.propose(supersedes=oid)
    def test_revoked_critic_invalidates(self):
        self.review(); oid=self.propose(); self.critique(oid)
        self.r.revoke(self.critic['reviewer_id'])
        self.assertEqual(self.s.list()[0]['state'],'critical_review_required')
    def test_revoked_evidence_reviewer(self):
        self.review(); oid=self.propose(); self.critique(oid)
        self.r.revoke(self.reviewer['reviewer_id'])
        self.assertEqual(self.s.list()[0]['state'],'reassessment_required')
    def test_rejection(self):
        oid=self.propose(); self.critique(oid,'reject')
        self.assertEqual(self.s.list()[0]['state'],'rejected')
    def test_evidence_review_after_proposal_requires_revision(self):
        oid=self.propose(); self.review()
        with self.assertRaises(DomainError): self.critique(oid)
