"""Private, verified point-in-time archives; never overwrite or purge live data."""
from pathlib import Path
import hashlib
import os
import tempfile
import json
from .core import Store, DomainError, canonical
from .security import private_database


def digest_file(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()


def archive(store, directory):
    """Publish an immutable-by-convention backup directory only after verification."""
    dest=Path(directory).absolute()
    private_database(dest.parent/'archive-placeholder')
    if dest.exists() or dest.is_symlink(): raise DomainError('archive destination already exists')
    # Exclusive directory creation; partial failures are removed, never overwriting an existing archive.
    dest.mkdir(mode=0o700)
    db=dest/'journal.sqlite3'; manifest=dest/'manifest.json'
    try:
        record=store.backup(db)
        db.chmod(0o600)
        payload={'format':1,'project':'yorphivesHQ2.0','events':record['events'],'head_hash':record['head_hash'],'database_sha256':digest_file(db)}
        with manifest.open('x',encoding='utf-8') as f:
            f.write(canonical(payload)+'\n');f.flush();os.fsync(f.fileno())
        manifest.chmod(0o600)
        return payload
    except BaseException:
        for p in dest.iterdir(): p.unlink()
        dest.rmdir();raise


def verify_archive(directory, expected_head=None):
    dest=Path(directory).absolute();db=dest/'journal.sqlite3';manifest=dest/'manifest.json'
    private_database(db)
    if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size>4096: raise DomainError('invalid archive manifest')
    try: p=json.loads(manifest.read_text())
    except (ValueError,UnicodeError) as exc: raise DomainError('invalid archive manifest') from exc
    if not isinstance(p,dict) or set(p)!={'format','project','events','head_hash','database_sha256'} or p['format']!=1 or p['project']!='yorphivesHQ2.0': raise DomainError('unsupported archive manifest')
    if expected_head is not None and expected_head!=p['head_hash']: raise DomainError('archive does not match independently retained head')
    if digest_file(db)!=p['database_sha256']: raise DomainError('archive database digest mismatch')
    # Verify on a copy: opening Store uses WAL mode and must not alter archive bytes.
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='hq-restore-drill-') as tmp:
        copy=Path(tmp)/'journal.sqlite3'
        with db.open('rb') as inp,copy.open('xb') as out:
            import shutil
            shutil.copyfileobj(inp,out,length=1024*1024)
        if digest_file(copy)!=p['database_sha256']: raise DomainError('archive changed during copy')
        with Store(copy) as restored:
            actual=restored.verify(); integrity=restored.db.execute('PRAGMA integrity_check').fetchone()[0]
        if actual!={'events':p['events'],'head_hash':p['head_hash']} or integrity!='ok': raise DomainError('restore drill failed')
    return {'state':'restore_drill_passed',**p,'independent_anchor_checked':expected_head is not None,'live_database_modified':False}
