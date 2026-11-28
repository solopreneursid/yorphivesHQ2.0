"""Independent local process: read-only scheduler and journal health probe."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from .core import Store, DomainError, POLICY, GENESIS
from .scheduler import DEFAULT_STORAGE_LIMIT
from .flow import now_seconds
from .security import private_database

def service_state():
    try:
        r=subprocess.run(['/usr/bin/systemctl','show','yorphives-hq.service','--property=ActiveState','--value'],capture_output=True,text=True,timeout=5,check=True)
        return r.stdout.strip()[:32]
    except (OSError,subprocess.SubprocessError):return 'unknown'

def probe(path):
    private_database(path)
    p=Path(path).absolute()
    alerts=[];count=0;head=GENESIS
    service=service_state()
    if service!='active': alerts.append('scheduler_not_confirmed_active')
    size=sum(f.stat().st_size for f in (Path(str(p)+s) for s in ('','-wal','-shm')) if f.exists())
    if size>=DEFAULT_STORAGE_LIMIT:alerts.append('storage_high_water')
    if not p.is_file():return {'state':'alert','alerts':alerts+['database_missing'],'service_state':service,'read_only':True}
    try:
        with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            for seq,row in enumerate(db.execute('SELECT * FROM events ORDER BY seq'),1):
                row=dict(row)
                if row['seq']!=seq or row['previous_hash']!=head or Store.digest(row)!=row['hash']:raise DomainError('journal mismatch')
                if seq==1 and (row['kind']!='genesis' or json.loads(row['payload'])!={'project':'yorphivesHQ2.0','policy':POLICY}):raise DomainError('genesis mismatch')
                head=row['hash'];count=seq
            if not count:raise DomainError('empty journal')
            if db.execute('PRAGMA quick_check').fetchall()[0][0]!='ok':alerts.append('sqlite_integrity_failed')
            schedules={}
            for row in db.execute("SELECT event_id,kind,payload FROM events WHERE kind IN ('schedule_created','schedule_paused','schedule_dispatched') ORDER BY seq"):
                data=json.loads(row['payload'])
                if row['kind']=='schedule_created':schedules[row['event_id']]={**data,'active':True}
                elif row['kind']=='schedule_paused':schedules[data['schedule_id']]['active']=False
                else:schedules[data['schedule_id']]['next_due']=data['next_due']
            now=now_seconds()
            if any(s['active'] and s['next_due']<now-2*s['interval'] for s in schedules.values()):alerts.append('overdue_schedules')
            db.rollback()
    except (sqlite3.Error,ValueError,KeyError):
        alerts.append('journal_unavailable_or_invalid')
    return {'state':'alert' if alerts else 'local_checks_passed','alerts':alerts,'service_state':service,'journal_events':count,'storage_bytes':size,'read_only':True,'remote_availability_verified':False,'automatic_repair':False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--db',required=True);a=p.parse_args(argv)
    try:
        r=probe(a.db);print(json.dumps(r));return 0 if r['state']=='local_checks_passed' else 2
    except (ValueError,OSError,sqlite3.Error):
        print('Watchdog could not inspect private state.',file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
