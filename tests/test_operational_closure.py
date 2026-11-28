import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from hq.core import Store,DomainError
from hq.security import enroll_owner,Reviewers
from hq.agents import Workforce,worker_state
from hq.restructuring import Restructuring
from hq.workforce_release import apply,rollback
from hq.archive import archive,verify_archive
from hq.checkpoint import compact
from hq.watchdog import probe
from hq.scheduler import Scheduler

class ClosureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'hq.sqlite3'
        self.store=Store(self.path,create=True);self.addCleanup(self.store.db.close)
        for f in Path(self.tmp.name).iterdir():f.chmod(0o600)
    def reviewed(self):
        owner=enroll_owner(self.store)['owner_credential']
        w=Workforce(self.store).configure('owner','worker','role',['integrity_check','memory_summary'],pending_limit=2)
        for i in range(3):
            tid=Workforce(self.store).submit(w['worker_id'],w['credential'],'memory_summary',str(i))['task_id']
            with self.store.transaction():self.store.append('task_failed','fixture',{'task_id':tid,'state':'dead_letter','attempts':3,'error':'fixture'})
        r=Restructuring(self.store);pid=r.propose(w['worker_id'],['integrity_check'],1,'reduce observed failures')
        reviewer=Reviewers(self.store).enroll('critic')
        r.review(pid,reviewer['reviewer_id'],reviewer['reviewer_credential'],'accept','reviewed')
        return owner,w,pid,reviewer
    def test_release_and_rollback_rotate_credentials(self):
        owner,w,pid,_=self.reviewed()
        with self.assertRaises(DomainError):apply(self.store,pid,'bad')
        out=apply(self.store,pid,owner)
        self.assertEqual(out['version'],2)
        self.assertEqual(Restructuring(self.store).list()[0]['state'],'applied_by_owner')
        self.assertEqual(worker_state(self.store)[w['worker_id']]['pending_limit'],1)
        with self.assertRaises(DomainError):Workforce(self.store).submit(w['worker_id'],w['credential'],'integrity_check','old')
        with self.assertRaises(DomainError):apply(self.store,pid,owner)
        reverted=rollback(self.store,out['release_id'],owner,'restore approved configuration')
        self.assertEqual(reverted['version'],3)
        self.assertEqual(Restructuring(self.store).list()[0]['state'],'rolled_back_by_owner')
        self.assertEqual(worker_state(self.store)[w['worker_id']]['pending_limit'],2)
        with self.assertRaises(DomainError):Workforce(self.store).submit(w['worker_id'],out['credential'],'integrity_check','old2')
        with self.assertRaises(DomainError):rollback(self.store,out['release_id'],owner,'duplicate')
    def test_revoked_critique(self):
        owner,w,pid,r=self.reviewed()
        Reviewers(self.store).revoke(r['reviewer_id'])
        with self.assertRaises(DomainError):apply(self.store,pid,owner)
        self.assertEqual(worker_state(self.store)[w['worker_id']]['version'],1)
    def test_checkpoint_preserves_full_chain(self):
        root=self.path.parent
        self.store.add_evidence('owner','fixture','test evidence')
        before=self.store.verify();a=archive(self.store,root/'archive')
        out=compact(root/'archive',root/'compact',a['head_hash'])
        self.assertEqual(out['journal_events_pruned'],0)
        self.assertEqual(verify_archive(root/'compact',a['head_hash'])['events'],before['events'])
        self.assertEqual(self.store.verify(),before)
        with self.assertRaises(DomainError):compact(root/'archive',root/'compact',a['head_hash'])
    def test_watchdog_no_mutation_and_service_alert(self):
        before=self.store.verify()
        with patch('hq.watchdog.service_state',return_value='inactive'):
            r=probe(self.path)
        self.assertIn('scheduler_not_confirmed_active',r['alerts'])
        self.assertEqual(self.store.verify(),before)
        with patch('hq.watchdog.service_state',return_value='active'):
            self.assertEqual(probe(self.path)['state'],'local_checks_passed')
    def test_watchdog_overdue(self):
        with patch('hq.scheduler.now_seconds',return_value=100):
            Scheduler(self.store).add('owner','fixture','integrity_check',60)
        with patch('hq.watchdog.now_seconds',return_value=1000),patch('hq.watchdog.service_state',return_value='active'):
            self.assertIn('overdue_schedules',probe(self.path)['alerts'])
