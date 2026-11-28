import tempfile
import unittest
from pathlib import Path
from hq.core import Store,DomainError
from hq.archive import archive,verify_archive

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=Store(self.root/'db',create=True);self.addCleanup(self.s.db.close)
        self.s.add_evidence('fixture','test','example');self.dest=self.root/'archive'
    def test_restore_drill(self):
        record=archive(self.s,self.dest);self.s.add_evidence('fixture','test','later')
        v=verify_archive(self.dest,record['head_hash']);self.assertTrue(v['independent_anchor_checked']);self.assertEqual(v['state'],'restore_drill_passed');self.assertEqual(self.s.verify()['events'],record['events']+1)
        self.assertEqual(verify_archive(self.dest)['database_sha256'],record['database_sha256'])
    def test_no_overwrite(self):
        archive(self.s,self.dest)
        with self.assertRaises(DomainError): archive(self.s,self.dest)
    def test_modified_backup(self):
        archive(self.s,self.dest)
        with (self.dest/'journal.sqlite3').open('ab') as f:f.write(b'tamper')
        with self.assertRaises(DomainError): verify_archive(self.dest)
    def test_anchor_mismatch(self):
        archive(self.s,self.dest)
        with self.assertRaises(DomainError): verify_archive(self.dest,'0'*64)
    def test_cli_restore_without_live_database(self):
        from hq.__main__ import main
        from contextlib import redirect_stdout
        import io
        archive(self.s,self.dest)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(['--db',str(self.root/'missing'),'archive-verify',str(self.dest)]),0)
        self.assertIn('restore_drill_passed',out.getvalue())
