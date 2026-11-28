import tempfile
import unittest
from pathlib import Path
from hq.core import Store, DomainError
from hq.evolution import Evolution, CHECKS, fingerprint
from hq.security import Reviewers

class EvolutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.base=self.root/'baseline'; self.new=self.root/'candidate'
        self.base.write_bytes(b'baseline'); self.new.write_bytes(b'candidate')
        self.store=Store(self.root/'db',create=True); self.addCleanup(self.store.db.close)
        self.e=Evolution(self.store); self.r=Reviewers(self.store)
        self.reviewer=self.r.enroll('test validator'); self.critic=self.r.enroll('test critic')
    def propose(self): return self.e.propose('runtime','fixture improvement','Apache-2.0','fixture',self.base,self.new)
    def evidence(self,kind):
        eid=self.store.add_evidence('fixture',f'update:{fingerprint(self.new)["sha256"]}:{kind}','synthetic attestation')
        self.r.review(self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],eid,'accepted','test only'); return eid
    def report(self,cid,cpu=9,mem=99):
        refs={k:self.evidence(k) for k in CHECKS}
        self.e.report(cid,self.base,self.new,refs,10,cpu,100,mem); return refs
    def critique(self,cid,reviewer=None):
        r=reviewer or self.critic
        return self.e.critique(cid,r['reviewer_id'],r['reviewer_credential'],'advance','test critique')
    def decide(self,cid): return self.e.decide(cid,self.base,self.new,'recommend_manual_release','test decision')
    def test_lifecycle(self):
        cid=self.propose(); self.report(cid); self.critique(cid); self.decide(cid)
        self.e.followup(cid,'observed_regression',self.evidence('outcome'),'test lesson')
        row=self.e.list()[0]; self.assertEqual(row['state'],'manual_release_recommended'); self.assertTrue(row['followup']['rollback_recommended']); self.assertFalse(row['decision']['executed']); self.assertEqual(row['decision']['authorization'],'none')
    def test_missing_report(self):
        cid=self.propose()
        with self.assertRaises(DomainError): self.decide(cid)
    def test_changed_artifact(self):
        cid=self.propose(); self.report(cid); self.critique(cid); self.new.write_bytes(b'changed')
        with self.assertRaises(DomainError): self.decide(cid)
    def test_regression(self):
        cid=self.propose(); self.report(cid,cpu=11)
        with self.assertRaises(DomainError): self.critique(cid)
        self.assertIn('CPU regression',self.e.list()[0]['gaps'])
    def test_separate_critic(self):
        cid=self.propose(); self.report(cid)
        with self.assertRaises(DomainError): self.critique(cid,self.reviewer)
    def test_revocation(self):
        cid=self.propose(); self.report(cid); self.critique(cid); self.r.revoke(self.reviewer['reviewer_id'])
        with self.assertRaises(DomainError): self.decide(cid)
    def test_critic_revocation_after_decision(self):
        cid=self.propose(); self.report(cid); self.critique(cid); self.decide(cid); self.r.revoke(self.critic['reviewer_id'])
        self.assertEqual(self.e.list()[0]['state'],'reassessment_required')
    def test_old_evidence(self):
        refs={k:self.evidence(k) for k in CHECKS}; cid=self.propose()
        with self.assertRaises(DomainError): self.e.report(cid,self.base,self.new,refs,10,9,100,99)
    def test_duplicate(self):
        self.propose()
        with self.assertRaises(DomainError): self.propose()
    def test_symlink_and_fifo(self):
        link=self.root/'link'; link.symlink_to(self.new)
        with self.assertRaises(OSError): fingerprint(link)
        import os
        pipe=self.root/'pipe'; os.mkfifo(pipe)
        with self.assertRaises(DomainError): fingerprint(pipe)
    def test_outcome_review_changes(self):
        cid=self.propose(); self.report(cid); self.critique(cid); self.decide(cid); eid=self.evidence('outcome'); self.e.followup(cid,'observed_success',eid,'lesson')
        self.r.review(self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],eid,'rejected','reassessment')
        self.assertEqual(self.e.list()[0]['state'],'reassessment_required')
