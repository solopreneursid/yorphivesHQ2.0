import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from hq.readiness import assess
from hq.core import Store, DomainError
from hq.agents import Workforce, worker_state
from hq.flow import now_seconds
from hq.restructuring import Restructuring
from hq.security import Reviewers


class ReadinessTests(unittest.TestCase):
    def test_read_only_and_never_claims_production(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'absent.sqlite3'; r=assess(p)
            self.assertFalse(p.exists()); self.assertFalse(r['production_ready']); self.assertEqual(r['authorization'],'none')
            self.assertIn('actual model inference',r['unverified'])
    def test_insecure_directory_and_symlink(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'db'; p.symlink_to(Path(d)/'target'); self.assertEqual(assess(p)['checks']['private_state']['state'],'blocked')
            p.unlink(); os.chmod(d,0o755)
            self.assertEqual(assess(p)['checks']['private_state']['state'],'blocked')


class RestructuringTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name)/'hq.db',create=True); self.addCleanup(self.store.db.close)
        self.worker=Workforce(self.store).configure('owner','research','review',['memory_summary','integrity_check'],pending_limit=2)
        self.r=Restructuring(self.store); self.reviewer=Reviewers(self.store).enroll('critic')
    def failures(self):
        for i in range(3):
            task=Workforce(self.store).submit(self.worker['worker_id'],self.worker['credential'],'memory_summary',str(i))['task_id']
            with self.store.transaction():
                self.store.append('task_failed','test-fixture',{'task_id':task,'state':'dead_letter','attempts':3,'error':'controlled test fixture'})
    def proposal(self):
        return self.r.propose(self.worker['worker_id'],['integrity_check'],1,'reduce workload after failures')
    def test_insufficient_observations(self):
        with self.assertRaises(DomainError): self.proposal()
    def test_review_and_revocation_without_mutation(self):
        self.failures(); p=self.proposal(); self.r.review(p,self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],'accept','reviewed fixture')
        self.assertEqual(self.r.list()[0]['state'],'founder_review_recommended')
        self.assertEqual(worker_state(self.store)[self.worker['worker_id']]['pending_limit'],2)
        self.assertFalse(self.r.list()[0]['executed']); Reviewers(self.store).revoke(self.reviewer['reviewer_id'])
        self.assertEqual(self.r.list()[0]['state'],'reassessment_required')
    def test_configuration_change_and_expansion(self):
        self.failures()
        with self.assertRaises(DomainError): self.r.propose(self.worker['worker_id'],['integrity_check'],3,'increase limit')
        p=self.proposal()
        with self.assertRaises(DomainError): self.proposal()
        Workforce(self.store).configure('owner','research','review',['integrity_check'],worker_id=self.worker['worker_id'])
        self.assertEqual(self.r.list()[0]['state'],'reassessment_required')
        with self.assertRaises(DomainError): self.r.review(p,self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],'accept','stale')
    def test_reviewer_credentials(self):
        self.failures(); p=self.proposal()
        with self.assertRaises(DomainError): self.r.review(p,self.reviewer['reviewer_id'],'invalid','accept','invalid')

if __name__=='__main__': unittest.main()
