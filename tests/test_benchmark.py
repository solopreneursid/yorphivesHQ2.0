import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hq.core import Store, DomainError
from hq.mind import Mind
from hq.benchmark import qualify, CASES

class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.store=Store(self.root/'db',create=True)
        r=self.root/'runner'; r.write_bytes(b'fixture'); r.chmod(0o700); w=self.root/'weights'; w.write_bytes(b'fixture')
        Mind(self.store).register('owner','fixture',r,w,'test fixture',cpu=1)
    def tearDown(self): self.store.db.close(); self.tmp.cleanup()
    def test_missing_sandbox_records_no_success(self):
        with patch('hq.mind.sandbox_available',return_value=False): result=qualify(self.store,'owner','fixture')
        self.assertFalse(result['completed']); self.assertEqual(result['passed'],0); self.assertEqual(Mind(self.store).usage()['runs_reserved'],0)
    def test_exact_fixture_results_and_cached_latency(self):
        outputs={prompt: expected for _,prompt,expected in CASES}
        with patch('hq.mind.sandbox_available',return_value=True),patch('hq.mind.run_isolated',side_effect=lambda spec,prompt:outputs[prompt]) as runner:
            result=qualify(self.store,'owner','fixture'); repeat=qualify(self.store,'owner','fixture')
        self.assertEqual(result['passed'],3); self.assertFalse(result['promotion_authorized']); self.assertEqual(runner.call_count,3)
        self.assertTrue(all(c['cached'] and c['wall_seconds'] is None for c in repeat['cases']))
    def test_deterministic_not_model(self):
        with self.assertRaises(DomainError): qualify(self.store,'owner','memory-summary')
