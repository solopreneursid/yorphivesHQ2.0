from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from hq.core import Store, DomainError
from hq.flow import Flow
from hq.agents import Workforce
from hq.scheduler import Scheduler


class WorkforceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'hq.db'
        self.store = Store(self.path, create=True)
        self.addCleanup(self.store.db.close)
        self.workforce = Workforce(self.store)
        self.worker = self.workforce.configure('owner', 'Analyst', 'Local evidence summary', ['memory_summary'])

    def submit(self, key='one', worker=None, kind='memory_summary', **kwargs):
        w = worker or self.worker
        return self.workforce.submit(w['worker_id'], w['credential'], kind, key, **kwargs)

    def test_auth_and_persistence(self):
        with Store(self.path) as other:
            result = Workforce(other).submit(self.worker['worker_id'], self.worker['credential'], 'memory_summary', 'one')
        self.assertTrue(result['created'])
        self.assertEqual(self.submit(), {'task_id': result['task_id'], 'created': False})
        self.assertNotIn(self.worker['credential'], str(self.store.rows()))
        self.assertNotIn('credential_digest', self.workforce.list()[0])
        self.assertNotIn('credential', self.workforce.list()[0])
        self.assertEqual(Flow(self.store).run()[0]['state'], 'succeeded')
        row = self.workforce.list()[0]
        self.assertEqual(row['lifetime_task_counts']['succeeded'], 1)
        self.assertEqual(row['handler_attempts'], 1)

    def test_invalid_token_and_scope(self):
        for worker, token in [(self.worker['worker_id'], 'invalid'), ('unknown', self.worker['credential'])]:
            with self.assertRaises(DomainError):
                self.workforce.submit(worker, token, 'memory_summary', 'bad')
        for kw in [{'kind':'integrity_check'}, {'kind':'deploy'}, {'cost_paise':1}, {'priority':4}, {'priority':True}, {'delay':-1}]:
            with self.assertRaises(DomainError): self.submit(**kw)
        self.assertEqual(Flow(self.store).list(), [])

    def test_generation_rotation_and_cancellation(self):
        self.submit(delay=900)
        updated = self.workforce.configure('owner', 'Analyst', 'New scope', ['integrity_check'], worker_id=self.worker['worker_id'])
        self.assertEqual(updated['version'], 2)
        self.assertNotEqual(updated['credential'], self.worker['credential'])
        with self.assertRaises(DomainError): self.submit('old')
        with self.assertRaises(DomainError): self.submit(worker=updated)
        self.assertTrue(self.submit(worker=updated, kind='integrity_check')['created'])
        self.assertEqual(Flow(self.store).list()[0]['state'], 'canceled')
        self.assertEqual(Flow(self.store).run()[0]['state'], 'succeeded')

    def test_suspension_and_reactivation(self):
        self.submit()
        self.workforce.suspend('owner', self.worker['worker_id'])
        with self.assertRaises(DomainError): self.submit('new')
        self.assertEqual(Flow(self.store).run(), [])
        self.assertEqual(self.workforce.list()[0]['lifetime_task_counts']['canceled'], 1)
        revised = self.workforce.configure('owner', 'Analyst', 'Reactivated', ['memory_summary'], worker_id=self.worker['worker_id'])
        self.assertTrue(self.submit(worker=revised)['created'])
        with self.assertRaises(DomainError): self.submit('old')

    def test_pending_limit_and_namespace(self):
        other = self.workforce.configure('owner', 'Second', 'Review', ['memory_summary'], pending_limit=1)
        a = self.submit()
        b = self.submit(worker=other)
        self.assertNotEqual(a['task_id'], b['task_id'])
        with self.assertRaises(DomainError): self.submit('two', worker=other)
        self.assertFalse(self.submit(worker=other)['created'])
        with self.assertRaises(DomainError): self.submit(priority=1)
        Flow(self.store).run(2)
        self.assertTrue(self.submit('two', worker=other)['created'])

    def test_registry_limits(self):
        for kwargs in [{'capabilities':['deploy']}, {'capabilities':['memory_summary','memory_summary']}, {'pending_limit':9}, {'pending_limit':True}, {'capabilities':[]}]:
            spec = dict(name='Other', role='test', capabilities=['memory_summary']); spec.update(kwargs)
            with self.assertRaises(DomainError): self.workforce.configure('owner', **spec)
        with self.assertRaises(DomainError): self.workforce.configure('owner','aNALYST','duplicate',['memory_summary'])
        with patch('hq.agents.MAX_ACTIVE_WORKERS', 1):
            with self.assertRaises(DomainError): self.workforce.configure('owner','Other','test',['memory_summary'])

    def test_daily_limit_survives_rotation(self):
        with patch('hq.agents.MAX_WORKER_DAILY_TASKS', 1), patch('hq.agents.now_seconds', return_value=100000), patch('hq.flow.now_seconds', return_value=100000):
            self.submit(); Flow(self.store).run()
            revised = self.workforce.configure('owner', 'Analyst', 'Rotated', ['memory_summary'], worker_id=self.worker['worker_id'])
            with self.assertRaises(DomainError): self.submit('next', worker=revised)
        with patch('hq.agents.MAX_WORKER_DAILY_TASKS', 1), patch('hq.agents.now_seconds', return_value=186400):
            self.assertTrue(self.submit('next', worker=revised)['created'])

    def test_concurrent_duplicate(self):
        def submit(_):
            with Store(self.path) as other:
                return Workforce(other).submit(self.worker['worker_id'], self.worker['credential'], 'memory_summary', 'race')
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, range(2)))
        self.assertEqual(sum(r['created'] for r in results), 1)
        self.assertEqual(results[0]['task_id'], results[1]['task_id'])

    def test_dispatch_rechecks_authority(self):
        self.submit()
        # Simulate a stale pending task after a journal-level configuration change.
        with self.store.transaction():
            self.store.append('worker_suspended', 'owner', {'worker_id': self.worker['worker_id'], 'version': 1})
        result = Flow(self.store).run()[0]
        self.assertEqual(result['state'], 'dead_letter')
        self.assertEqual(result['error'], 'worker authority expired')
        self.assertNotIn('output', result)

    def test_scheduler_integration_and_backup(self):
        self.submit()
        Scheduler(self.store).add('owner', 'check', 'integrity_check', 60)
        result = Scheduler(self.store).cycle()
        self.assertEqual(len(result['attempts']), 2)
        self.assertEqual(self.workforce.list()[0]['lifetime_task_counts']['succeeded'], 1)
        backup = self.path.with_name('backup.db')
        self.store.backup(backup)
        with Store(backup) as restored:
            self.assertEqual(Workforce(restored).list(), self.workforce.list())

    def test_global_quota(self):
        Flow(self.store).enqueue('owner', 'integrity_check', 'operator')
        with patch('hq.flow.MAX_PENDING', 1):
            with self.assertRaises(DomainError): self.submit()


if __name__ == '__main__':
    unittest.main()
