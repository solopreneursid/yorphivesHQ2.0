"""Prepare an isolated rollback database; never replace live state."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
from .archive import verify_archive, digest_file
from .core import DomainError, Store
from .security import private_database

MAX_DATABASE_BYTES=96*1024*1024

def stage(archive_dir,destination,expected_head):
    if not isinstance(expected_head,str) or not re.fullmatch(r'[a-f0-9]{64}',expected_head):
        raise DomainError('independently retained journal head required')
    source=Path(archive_dir).absolute()/'journal.sqlite3'
    private_database(source)
    if not source.is_file() or source.stat().st_size>MAX_DATABASE_BYTES: raise DomainError('archive exceeds recovery budget')
    manifest=verify_archive(archive_dir,expected_head)
    dest=Path(destination).absolute()
    private_database(dest.parent/'recovery-placeholder')
    if dest.exists() or dest.is_symlink(): raise DomainError('staging directory already exists')
    dest.mkdir(mode=0o700)
    copy=dest/'journal.sqlite3'
    try:
        with source.open('rb') as inp,copy.open('xb') as out:
            remaining=MAX_DATABASE_BYTES
            while True:
                chunk=inp.read(min(1024*1024,remaining+1))
                if not chunk: break
                remaining-=len(chunk)
                if remaining<0: raise DomainError('archive exceeds recovery budget')
                out.write(chunk)
            out.flush();os.fsync(out.fileno())
        copy.chmod(0o600)
        if digest_file(copy)!=manifest['database_sha256']: raise DomainError('archive changed during staging')
        with Store(copy) as restored:
            if restored.verify()!={'events':manifest['events'],'head_hash':expected_head} or restored.db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                raise DomainError('staged recovery verification failed')
        return {'state':'isolated_recovery_staged','events':manifest['events'],'head_hash':expected_head,'live_database_modified':False,'authorization':'none'}
    except BaseException:
        shutil.rmtree(dest)
        raise

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive');parser.add_argument('destination');parser.add_argument('expected_head')
    args=parser.parse_args(argv)
    try: print(json.dumps(stage(args.archive,args.destination,args.expected_head),indent=2));return 0
    except (ValueError,OSError,sqlite3.Error):
        print('Recovery staging failed.',file=sys.stderr);return 1

if __name__=='__main__': raise SystemExit(main())
