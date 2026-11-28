import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from hq.core import Store, DomainError, decision

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'hq.sqlite3'
        self.store = Store(self.path, create=True)
        self.addCleanup(self.store.db.close)

    def evidence(self):
        return self.store.add_evidence('collector', 'fixture:synthetic', 'Synthetic test observation only')

    def test_genesis_no_inherited_data(self):
        status = self.store.status()
        self.assertEqual(status['events'], 1)
        self.assertEqual(status['evidence_count'], 0)
        self.assertEqual(status['external_services'], [])
        self.assertEqual(status['policy']['external_budget_inr_paise'], 0)

    def test_governance_deny_by_default(self):
        for action in ['deploy', 'purchase', 'experiment', 'self_update', 'network', 'unknown']:
            self.assertFalse(self.store.authorize('test', action, 0)['allowed'])
        self.assertFalse(self.store.authorize('test', 'analyze', 1)['allowed'])
        self.assertTrue(self.store.authorize('test', 'analyze', 0)['allowed'])
        self.assertFalse(self.store.authorize('test', 'recommend', 0)['executed'])
        for cost in [-1, True, 1.5]:
            with self.assertRaises(DomainError): decision('observe', cost)
        self.assertEqual(self.store.verify()['events'], 10)

    def test_review_and_recommendation(self):
        eid = self.evidence()
        with self.assertRaises(DomainError): self.store.recommend('strategist', 'test', 'thesis', 'counter', [eid])
        with self.assertRaises(DomainError): self.store.review('COLLECTOR', eid, 'accepted', 'test')
        self.store.review('reviewer', eid, 'accepted', 'test rationale')
        pid = self.store.recommend('strategist', 'test', 'thesis', 'counter', [eid])
        self.assertEqual(self.store.status()['recommendation_count'], 1)
        self.assertEqual(self.store.state()[2][pid]['authorization'], 'none')
        self.store.review('reviewer', eid, 'rejected', 'contradictory test evidence')
        self.assertEqual(self.store.status()['recommendations_needing_reassessment'], [pid])

    def test_invalid_data_atomic(self):
        with self.assertRaises(DomainError): self.store.add_evidence('test', '', 'observation')
        with self.assertRaises(DomainError): self.store.review('test', 'missing', 'accepted', 'reason')
        self.assertEqual(self.store.verify()['events'], 1)

    def test_append_only_and_tamper_detection(self):
        self.evidence()
        with self.assertRaises(sqlite3.IntegrityError): self.store.db.execute('UPDATE events SET actor="bad" WHERE seq=2')
        with self.assertRaises(sqlite3.IntegrityError): self.store.db.execute('DELETE FROM events WHERE seq=2')
        self.store.db.execute('DROP TRIGGER events_no_update')
        self.store.db.execute('UPDATE events SET actor="bad" WHERE seq=2')
        with self.assertRaises(DomainError): self.store.verify()

    def test_backup_restore_export(self):
        self.evidence()
        backup = Path(self.tmp.name) / 'backup.sqlite3'
        export = Path(self.tmp.name) / 'events.json'
        original = self.store.verify()
        self.assertEqual(self.store.backup(backup), original)
        self.store.export(export)
        self.assertEqual(len(json.loads(export.read_text())['events']), 2)
        with self.assertRaises(FileExistsError): self.store.export(export)
        with self.assertRaises(FileExistsError): self.store.backup(backup)
        self.store.db.close()
        self.path.unlink()
        with Store(backup) as restored:
            self.assertEqual(restored.verify(), original)
            self.assertEqual(restored.status()['evidence_count'], 1)

    def test_reopen_and_idempotent_init(self):
        self.evidence()
        with Store(self.path, create=True) as second:
            self.assertEqual(second.verify(), self.store.verify())

    def test_foreign_database_not_initialized(self):
        foreign = Path(self.tmp.name) / 'foreign.sqlite3'
        with closing(sqlite3.connect(foreign)) as conn:
            conn.execute('CREATE TABLE unrelated (id INTEGER)')
        with self.assertRaises(sqlite3.Error): Store(foreign, create=True)
        with closing(sqlite3.connect(foreign)) as conn:
            self.assertEqual(conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [('unrelated',)])

    def test_missing_database_fails_closed(self):
        missing = Path(self.tmp.name) / 'missing.sqlite3'
        with self.assertRaises(DomainError): Store(missing)
        self.assertFalse(missing.exists())

if __name__ == '__main__': unittest.main()
