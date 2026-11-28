import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from hq.core import Store, DomainError
from hq.mind import Mind, DAILY_RUNS, run_isolated
from hq.security import private_database, enroll_owner, owner_gate


class MindTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = Store(self.root / 'hq.db', create=True)
        self.mind = Mind(self.store)
    def tearDown(self):
        self.store.db.close(); self.temp.cleanup()
    def register(self):
        runner = self.root / 'runner'; runner.write_bytes(b'fixture'); runner.chmod(0o700)
        weights = self.root / 'weights'; weights.write_bytes(b'fixture weights')
        return self.mind.register('owner', 'fixture-v1', runner, weights, 'test fixture only')
    def test_deterministic_cache_and_evidence_invalidation(self):
        first = self.mind.infer('owner')
        self.assertEqual(first['assurance'], 'deterministic_summary')
        self.assertEqual(json.loads(first['output'])['evidence'], 0)
        self.assertTrue(self.mind.infer('owner')['cached'])
        self.store.add_evidence('owner', 'local', 'observation')
        next_result = self.mind.infer('owner')
        self.assertFalse(next_result['cached'])
        self.assertEqual(json.loads(next_result['output'])['evidence'], 1)
        self.assertEqual(self.mind.usage()['runs_reserved'], 2)
    def test_budget_and_cache(self):
        for i in range(DAILY_RUNS): self.mind.infer('owner', prompt=str(i))
        with self.assertRaisesRegex(DomainError, 'budget'): self.mind.infer('owner', prompt='new')
        self.assertTrue(self.mind.infer('owner', prompt='0')['cached'])
    def test_inventory_and_disable(self):
        spec = self.register()
        self.assertEqual(len(spec['runner']['sha256']), 64)
        self.assertEqual(len(self.mind.models()), 2)
        with self.assertRaises(DomainError): self.register()
        self.mind.disable('owner', spec['id'])
        with self.assertRaisesRegex(DomainError, 'disabled'): self.mind.infer('owner', spec['id'])
    def test_sandbox_unavailable_no_charge(self):
        spec = self.register()
        with patch('hq.mind.sandbox_available', return_value=False):
            with self.assertRaisesRegex(DomainError, 'sandbox'): self.mind.infer('owner', spec['id'])
        self.assertEqual(self.mind.usage()['runs_reserved'], 0)
    def test_adapter_result_is_draft(self):
        spec = self.register()
        with patch('hq.mind.sandbox_available', return_value=True), patch('hq.mind.run_isolated', return_value='fixture output') as runner:
            result = self.mind.infer('owner', spec['id'], 'investigate')
            self.assertEqual(result['assurance'], 'unverified_model_draft')
            self.assertTrue(self.mind.infer('owner', spec['id'], 'investigate')['cached'])
            runner.assert_called_once()
        self.assertEqual(len(self.store.state()[0]), 0)
    def test_failure_charged_and_not_cached(self):
        spec = self.register()
        with patch('hq.mind.sandbox_available', return_value=True), patch('hq.mind.run_isolated', side_effect=TimeoutError):
            self.assertEqual(self.mind.infer('owner', spec['id'])['state'], 'failed')
            self.assertEqual(self.mind.infer('owner', spec['id'])['state'], 'failed')
        self.assertEqual(self.mind.usage()['cpu_seconds_reserved'], 20)
    def test_changed_artifact_rejected_before_launch(self):
        spec = self.register(); Path(spec['runner']['path']).write_bytes(b'tampered')
        with patch('hq.mind.sandbox_available', return_value=True), patch('hq.mind.subprocess.Popen') as proc:
            with self.assertRaisesRegex(DomainError, 'fingerprint'): run_isolated(spec, 'test')
            proc.assert_not_called()
    def test_abandoned_reservation(self):
        from hq.flow import now_seconds
        with self.store.transaction():
            self.store.append('inference_reserved','owner', {'run_id':'abandoned','key':'x','state':'reserved','started_at':now_seconds(),'expires_at':now_seconds()+60,'reserved_cpu_seconds':30})
        with self.assertRaisesRegex(DomainError,'reserved'): self.mind.infer('owner')
        self.assertEqual(self.mind.usage()['cpu_seconds_reserved'],30)
    def test_owner_auth(self):
        with self.assertRaisesRegex(DomainError,'enroll'): owner_gate(self.store,'status')
        token = enroll_owner(self.store)['owner_credential']
        with patch('sys.stdin.isatty', return_value=False), patch('sys.stdin.readline', return_value='bad\n'):
            with self.assertRaisesRegex(DomainError,'invalid'): owner_gate(self.store,'status')
        with patch('sys.stdin.isatty', return_value=False), patch('sys.stdin.readline', return_value=token+'\n'):
            owner_gate(self.store,'status')
        with self.assertRaises(DomainError): enroll_owner(self.store)
        self.assertNotIn(token, str(self.store.rows()))
    def test_private_paths(self):
        p = self.root / 'private'; p.mkdir(mode=0o700)
        private_database(p / 'hq.db', creating=True)
        p.chmod(0o755)
        with self.assertRaises(DomainError): private_database(p / 'hq.db', creating=True)
