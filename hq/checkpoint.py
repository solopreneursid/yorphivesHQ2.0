"""Versioned, compact full-history recovery copy. No live journal pruning.

The compacted SQLite file retains every event and the original chain. This is
physical page compaction, not a semantic snapshot or permission to delete history.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from .archive import digest_file,verify_archive
from .core import Store, DomainError, canonical
from .recovery import stage, MAX_DATABASE_BYTES
from .security import private_database

def compact(archive_dir,destination,expected_head):
    dest=Path(destination).absolute()
    result=stage(archive_dir,dest,expected_head)
    db=dest/'journal.sqlite3'
    try:
        before=db.stat().st_size
        with Store(db) as copy:
            # Checkpoint before VACUUM and ensure no uncheckpointed frames survive.
            copy.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            copy.db.execute('VACUUM')
            copy.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            if copy.verify()!={'events':result['events'],'head_hash':expected_head}:
                raise DomainError('compaction changed journal')
        if db.stat().st_size>MAX_DATABASE_BYTES: raise DomainError('checkpoint exceeds size cap')
        payload={'format':1,'project':'yorphivesHQ2.0','events':result['events'],'head_hash':expected_head,'database_sha256':digest_file(db)}
        with (dest/'manifest.json').open('x',encoding='utf-8') as f:
            f.write(canonical(payload)+'\n');f.flush();os.fsync(f.fileno())
        (dest/'manifest.json').chmod(0o600)
        verified=verify_archive(dest,expected_head)
        return {'state':'full_history_checkpoint_verified','format_version':1,'events':verified['events'],'head_hash':expected_head,'bytes_before':before,'bytes_after':db.stat().st_size,'journal_events_pruned':0,'live_database_modified':False}
    except BaseException:
        shutil.rmtree(dest)
        raise

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive');p.add_argument('destination');p.add_argument('expected_head')
    a=p.parse_args(argv)
    try: print(json.dumps(compact(a.archive,a.destination,a.expected_head),indent=2));return 0
    except (ValueError,OSError,sqlite3.Error):
        print('Checkpoint refused.',file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
