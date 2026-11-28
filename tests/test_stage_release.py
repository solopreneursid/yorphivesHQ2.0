import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from deploy.stage_release import prepare,verify

class ReleaseStagingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.repo=self.root/'repo';self.repo.mkdir()
        self.git('init','-q')
        self.git('config','user.email','fixture@example.invalid')
        self.git('config','user.name','fixture')
        (self.repo/'app.py').write_text('original\n')
        self.git('add','app.py');self.git('commit','-qm','fixture')
        self.commit=self.git('rev-parse','HEAD').strip()
    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.repo),*args],text=True)
    def test_pin_ignores_untracked_and_modified_files(self):
        (self.repo/'secret.txt').write_text('fixture')
        (self.repo/'app.py').write_text('modified\n')
        dest=self.root/'stage'
        self.assertEqual(prepare(self.repo,dest,self.commit)['state'],'source_staged')
        self.assertEqual((dest/'app.py').read_text(),'original\n')
        self.assertFalse((dest/'secret.txt').exists())
        self.assertEqual(verify(dest,self.commit)['state'],'manifest_matches')
        (dest/'app.py').write_text('changed')
        with self.assertRaises(ValueError):verify(dest,self.commit)
        with self.assertRaises(ValueError):prepare(self.repo,dest,self.commit)
    def test_symlink_rejected(self):
        (self.repo/'link').symlink_to('/etc/passwd')
        self.git('add','link');self.git('commit','-qm','symlink fixture')
        head=self.git('rev-parse','HEAD').strip()
        dest=self.root/'stage'
        with self.assertRaises(ValueError):prepare(self.repo,dest,head)
        self.assertFalse(dest.exists())

    def test_nested_manifest_name_is_not_excluded(self):
        nested=self.repo/'nested';nested.mkdir()
        (nested/'.hq2-release-manifest.json').write_text('tracked fixture')
        self.git('add','nested');self.git('commit','-qm','nested fixture')
        head=self.git('rev-parse','HEAD').strip();dest=self.root/'stage'
        prepare(self.repo,dest,head)
        (dest/'nested'/'.hq2-release-manifest.json').write_text('changed')
        with self.assertRaises(ValueError):verify(dest,head)
