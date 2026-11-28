import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hq.core import Store, DomainError
from hq.operation import configure,tick,status,strategic_tasks
from hq.archive import archive
from hq.recovery import stage

class OperationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.store=Store(self.root/'live.sqlite3',create=True)
        self.addCleanup(self.store.db.close)

    def test_disabled_no_mutation(self):
        head=self.store.verify()
        self.assertEqual(tick(self.store)['state'],'disabled')
        self.assertEqual(head,self.store.verify())

    def test_qualification_required(self):
        with self.assertRaises(DomainError): configure(self.store,True,'missing')

    def test_empty_scan_and_interval(self):
        with patch('hq.operation._qualified_id',return_value='qualification'):
            configure(self.store,True,'model')
            self.assertEqual(tick(self.store)['state'],'no_eligible_evidence')
            self.assertEqual(tick(self.store)['state'],'interval_limited')
            self.assertEqual(status(self.store)['daily_reservations'],1)

    def test_revoked_during_generation(self):
        source={'evidence_id':'fixture','eligible_for_comparison':True}
        with patch('hq.operation._qualified_id',return_value='qualification'),patch('hq.operation._select',return_value=(1,source)):
            configure(self.store,True,'model')
            def changed(*args,guard=None):
                configure(self.store,False)
                guard()
            with patch('hq.operation.Semantic.generate',side_effect=changed):
                self.assertEqual(tick(self.store)['state'],'blocked_or_failed')
            self.assertFalse(status(self.store)['enabled'])

    def test_daily_limit(self):
        with patch('hq.operation._qualified_id',return_value='qualification'),patch('hq.operation.now_seconds',return_value=100000):
            configure(self.store,True,'model')
            for i in range(4):
                with patch('hq.operation.now_seconds',return_value=100000+i*3600):
                    self.assertEqual(tick(self.store)['state'],'no_eligible_evidence')
            with patch('hq.operation.now_seconds',return_value=114400):
                self.assertEqual(tick(self.store)['state'],'daily_budget_reached')

    def test_recovery_requires_anchor_and_never_overwrites(self):
        # Archive helpers require private database paths.
        self.root.chmod(0o700)
        backup=archive(self.store,self.root/'archive')
        before=self.store.verify()
        with self.assertRaises(DomainError): stage(self.root/'archive',self.root/'bad','0'*64)
        result=stage(self.root/'archive',self.root/'staged',backup['head_hash'])
        self.assertEqual(result['state'],'isolated_recovery_staged')
        self.assertEqual(before,self.store.verify())
        with Store(self.root/'staged'/'journal.sqlite3') as restored:
            self.assertEqual(restored.verify(),before)
        with self.assertRaises(DomainError): stage(self.root/'archive',self.root/'staged',backup['head_hash'])

    def test_lesson_tasks_do_not_grant_authority(self):
        context={'outcomes':[{'prior_revision':True,'experiment_id':'e','threshold_met':False,'limitations':'fixture','evidence_id':'x','review_id':'r'}],'stale_outcomes':0}
        with patch('hq.operation.learning_context',return_value=context):
            r=strategic_tasks(self.store,'o')
        self.assertEqual(r['tasks'][0]['kind'],'review_previous_experiment')
        self.assertEqual(r['authorization'],'none')
