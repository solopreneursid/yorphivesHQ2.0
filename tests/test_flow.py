from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from hq.core import Store, DomainError
from hq.flow import Flow, HANDLERS


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'hq.sqlite3'
        self.store = Store(self.path, create=True)
        self.addCleanup(self.store.db.close)
        self.flow = Flow(self.store)

    def test_persistence_and_idempotency(self):
        first = self.flow.enqueue('operator', 'integrity_check', 'once')
        self.assertTrue(first['created'])
        with Store(self.path) as other:
            flow = Flow(other)
            self.assertEqual(flow.enqueue('operator', 'integrity_check', 'once'),
                             {'task_id': first['task_id'], 'created': False})
            self.assertEqual(flow.run()[0]['state'], 'succeeded')
        self.assertEqual(self.flow.run(), [])
        with self.assertRaises(DomainError):
            self.flow.enqueue('operator', 'memory_summary', 'once')

    def test_priority_and_delay(self):
        with patch('hq.flow.now_seconds', return_value=1000):
            self.flow.enqueue('operator', 'integrity_check', 'low', priority=1)
            high = self.flow.enqueue('operator', 'memory_summary', 'high', priority=9)
            delayed = self.flow.enqueue('operator', 'integrity_check', 'later', delay=10)
            self.assertEqual(self.flow.run(20)[0]['task_id'], high['task_id'])
            self.assertEqual(self.flow.run(), [])
        with patch('hq.flow.now_seconds', return_value=1010):
            self.assertEqual(self.flow.run()[0]['task_id'], delayed['task_id'])

    def test_reject_external_spend_and_unknown_tasks(self):
        with self.assertRaises(DomainError):
            self.flow.enqueue('operator', 'deploy', 'bad')
        with self.assertRaises(DomainError):
            self.flow.enqueue('operator', 'integrity_check', 'paid', cost_paise=1)
        self.assertEqual(self.flow.list(), [])
        self.assertEqual(self.store.verify()['events'], 3)

    def test_limits(self):
        with patch('hq.flow.MAX_PENDING', 1):
            self.flow.enqueue('operator', 'memory_summary', 'one')
            with self.assertRaises(DomainError):
                self.flow.enqueue('operator', 'memory_summary', 'two')
        for n in (0, 21, True):
            with self.assertRaises(DomainError): self.flow.run(n)

    def test_retries_and_dead_letter(self):
        def fail(_):
            raise RuntimeError('private details')
        with patch.dict(HANDLERS, {'integrity_check': ('observe', fail)}):
            with patch('hq.flow.now_seconds', return_value=1000):
                self.flow.enqueue('operator', 'integrity_check', 'retry')
                self.assertEqual(self.flow.run()[0]['state'], 'pending')
                self.assertEqual(self.flow.run(), [])
            with patch('hq.flow.now_seconds', return_value=1030):
                self.assertEqual(self.flow.run()[0]['attempts'], 2)
            with patch('hq.flow.now_seconds', return_value=1090):
                self.assertEqual(self.flow.run()[0]['state'], 'dead_letter')
                self.assertEqual(self.flow.run(), [])
        self.assertEqual(self.flow.list()[0]['error'], 'RuntimeError')

    def test_concurrent_workers_no_duplicate_completion(self):
        self.flow.enqueue('operator', 'integrity_check', 'parallel')
        def run(_):
            with Store(self.path) as other:
                return Flow(other).run()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, range(2)))
        self.assertEqual(sum(map(len, results)), 1)
        self.assertEqual(self.flow.list()[0]['attempts'], 1)

    def test_interruption_rolls_back(self):
        self.flow.enqueue('operator', 'integrity_check', 'interrupt')
        def interrupt(_):
            raise KeyboardInterrupt()
        with patch.dict(HANDLERS, {'integrity_check': ('observe', interrupt)}):
            with self.assertRaises(KeyboardInterrupt): self.flow.run()
        self.assertEqual(self.flow.list()[0]['attempts'], 0)
        self.assertEqual(self.flow.run()[0]['state'], 'succeeded')
