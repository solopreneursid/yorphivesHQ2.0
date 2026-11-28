from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from hq.core import Store, DomainError
from hq.flow import Flow
from hq.scheduler import Scheduler


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'db.sqlite3'
        self.store = Store(self.path, create=True)
        self.addCleanup(self.store.db.close)
        self.scheduler = Scheduler(self.store)

    def add(self):
        with patch('hq.scheduler.now_seconds', return_value=1000):
            return self.scheduler.add('operator', 'integrity', 'integrity_check', 60)

    def test_cadence_coalesces_missed_runs(self):
        self.add()
        with patch('hq.scheduler.now_seconds', return_value=1250), patch('hq.flow.now_seconds', return_value=1250):
            result = self.scheduler.cycle()
            self.assertEqual(len(result['dispatched']), 1)
            self.assertEqual(result['attempts'][0]['state'], 'succeeded')
            self.assertEqual(self.scheduler.cycle()['dispatched'], [])
        self.assertEqual(self.scheduler.list()[0]['next_due'], 1300)
        with patch('hq.scheduler.now_seconds', return_value=1300):
            self.assertEqual(len(self.scheduler.dispatch()), 1)

    def test_pending_suppresses_overlap(self):
        self.add()
        with patch('hq.scheduler.now_seconds', return_value=1000):
            self.scheduler.dispatch()
        with patch('hq.scheduler.now_seconds', return_value=1300):
            self.assertEqual(self.scheduler.dispatch(), [])
        self.assertEqual(len(Flow(self.store).list()), 1)

    def test_pause_is_durable(self):
        sid = self.add()
        self.scheduler.pause('operator', sid)
        with Store(self.path) as other:
            self.assertFalse(Scheduler(other).list()[0]['active'])
            self.assertEqual(Scheduler(other).dispatch(), [])

    def test_policy_and_limits(self):
        self.add()
        for kind, interval, name in [('deploy', 60, 'bad'), ('integrity_check', 1, 'bad'), ('integrity_check', 60, 'INTEGRITY')]:
            with self.assertRaises(DomainError):
                self.scheduler.add('operator', name, kind, interval)
        with patch('hq.scheduler.MAX_SCHEDULES', 1):
            with self.assertRaises(DomainError):
                self.scheduler.add('operator', 'other', 'memory_summary', 60)

    def test_storage_high_water_stops_before_dispatch(self):
        self.add()
        result = self.scheduler.cycle(storage_limit=1)
        self.assertEqual(result['stop_reason'], 'storage_high_water')
        self.assertEqual(Flow(self.store).list(), [])
        self.assertGreater(result['storage_bytes'], 1)

    def test_concurrent_dispatch(self):
        self.add()
        def dispatch(_):
            with Store(self.path) as other:
                return Scheduler(other).dispatch()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(dispatch, range(2)))
        self.assertEqual(sum(map(len, results)), 1)
        self.assertEqual(len(Flow(self.store).list()), 1)

    def test_queue_saturation_defers_schedule(self):
        self.add()
        Flow(self.store).enqueue('operator', 'memory_summary', 'existing')
        with patch('hq.flow.MAX_PENDING', 1):
            self.assertEqual(self.scheduler.dispatch(), [])
        self.assertEqual(self.scheduler.list()[0]['next_due'], 1000)
        self.assertEqual(len(self.scheduler.dispatch()), 1)

    def test_dispatch_rolls_back_on_failure(self):
        self.add()
        append = self.store.append
        def broken(kind, actor, payload):
            if kind == 'schedule_dispatched':
                raise RuntimeError('interruption')
            return append(kind, actor, payload)
        with patch.object(self.store, 'append', side_effect=broken):
            with self.assertRaises(RuntimeError):
                self.scheduler.dispatch()
        self.assertEqual(Flow(self.store).list(), [])
        self.assertEqual(self.scheduler.list()[0]['next_due'], 1000)
        self.assertEqual(len(self.scheduler.dispatch()), 1)

    def test_runner_stops_on_storage_limit(self):
        result = self.scheduler.serve(seconds=1, storage_limit=1)
        self.assertEqual(result['cycles'], 1)
        self.assertEqual(result['stop_reason'], 'storage_high_water')

    def test_bounded_runner(self):
        with patch('hq.scheduler.time.monotonic', side_effect=[0, 0, 0, 0, 1, 1]):
            with patch('hq.scheduler.time.sleep'):
                result = self.scheduler.serve(seconds=1)
        self.assertEqual(result['cycles'], 1)
        self.assertEqual(result['stop_reason'], 'duration_elapsed')
