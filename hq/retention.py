"""Non-destructive archive rotation advice. Never unlink or compact the journal."""
from pathlib import Path
import sqlite3
from .archive import verify_archive
from .core import DomainError
from .flow import bounded_int
from .security import private_database

MAX_ARCHIVES=32


def retention_plan(directory, keep=3):
    bounded_int(keep,'archives to retain',2,MAX_ARCHIVES)
    root=Path(directory).absolute(); private_database(root/'retention-placeholder')
    candidates=[]; invalid=[]
    for entry in root.iterdir():
        if len(candidates)+len(invalid)>=MAX_ARCHIVES: raise DomainError('archive inventory exceeds bounded scan limit')
        if entry.is_symlink() or not entry.is_dir():
            invalid.append({'name':entry.name,'reason':'not a regular archive directory'}); continue
        try:
            db=entry/'journal.sqlite3'
            if db.is_symlink() or not db.is_file() or db.stat().st_size>64*1024**2: raise DomainError('archive exceeds scan limit')
            result=verify_archive(entry)
            size=(entry/'journal.sqlite3').stat().st_size+(entry/'manifest.json').stat().st_size
            candidates.append({'name':entry.name,'events':result['events'],'head_hash':result['head_hash'],'bytes':size})
        except (DomainError,OSError,ValueError,KeyError,TypeError,sqlite3.Error): invalid.append({'name':entry.name,'reason':'archive verification failed'})
    candidates.sort(key=lambda r:(-r['events'],r['name']))
    # Multiple valid histories at a sequence indicate an ambiguous lineage. Do not advise rotation.
    by_count={}
    for row in candidates:by_count.setdefault(row['events'],set()).add(row['head_hash'])
    ambiguous=any(len(h)>1 for h in by_count.values())
    return {'verified_archives':candidates,'invalid_archives':invalid,'retain': [r['name'] for r in candidates[:keep]],'review_for_offline_retention':[] if ambiguous or invalid else [r['name'] for r in candidates[keep:]],'ambiguous_history':ambiguous,'total_verified_bytes':sum(r['bytes'] for r in candidates),'lineage_independently_verified':False,'deletion_authorized':False,'live_database_modified':False}
