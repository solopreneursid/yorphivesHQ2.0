"""Evidence-driven technology watches over existing owner-enrolled sources.

No downloads, installation, compatibility, security or licensing claims. A
changed, reviewed excerpt is only a candidate for further technical assessment.
"""
import argparse
import json
import sqlite3
import sys
from .core import Store, DomainError, required
from .intelligence import _profile
from .research import Research
from .security import owner_gate, private_database

MAX_WATCHES=16

def _state(store):
    watches={}
    for row in store.db.execute("SELECT event_id,kind,payload FROM events WHERE kind IN ('technology_watch','technology_watch_disabled') ORDER BY seq"):
        p=json.loads(row['payload'])
        if row['kind']=='technology_watch':watches[row['event_id']]={**p,'watch_id':row['event_id'],'active':True}
        else:watches[p['watch_id']]['active']=False
    return watches

def register(store,component,source_id):
    component=required(component,'component',128)
    source_id=required(source_id,'source ID',128)
    with store.transaction():
        store.verify(); watches=_state(store);source=Research(store)._state()[0].get(source_id)
        if not source or not source['enabled']:raise DomainError('enabled enrolled source required')
        if len(watches)>=MAX_WATCHES or any(w['active'] and w['component'].casefold()==component.casefold() and w['source_id']==source_id for w in watches.values()):
            raise DomainError('watch capacity or duplicate watch')
        latest=store.db.execute("SELECT payload FROM events WHERE kind='evidence' AND json_extract(payload,'$.source_id')=? ORDER BY seq DESC LIMIT 1",(source_id,)).fetchone()
        baseline=json.loads(latest['payload'])['body_sha256'] if latest else None
        return store.append('technology_watch','local-os-owner',{'component':component,'source_id':source_id,'baseline_sha256':baseline,'authorization':'none'})

def disable(store,watch_id):
    with store.transaction():
        store.verify()
        if not _state(store).get(watch_id,{}).get('active'):raise DomainError('active watch required')
        return store.append('technology_watch_disabled','local-os-owner',{'watch_id':watch_id})

def scan_in_transaction(store):
    sources=Research(store)._state()[0];rows=[]
    for w in _state(store).values():
        if not w['active']:continue
        p={**w,'evidence_id':None,'review_id':None,'state':'awaiting_collection','license_verified':False,'compatibility_verified':False,'security_verified':False,'authorization':'none'}
        source=sources.get(w['source_id'])
        if not source or not source['enabled']:p['state']='source_disabled'
        else:
            row=store.db.execute("SELECT event_id FROM events WHERE kind='evidence' AND json_extract(payload,'$.source_id')=? ORDER BY seq DESC LIMIT 1",(w['source_id'],)).fetchone()
            if row:
                profile=_profile(store,row['event_id'])
                p.update(evidence_id=profile['evidence_id'],review_id=profile['review_id'],body_sha256=profile['body_sha256'],flags=profile['flags'])
                if not profile['eligible_for_comparison']:p['state']='review_or_freshness_required'
                elif profile['body_sha256']==w['baseline_sha256']:p['state']='baseline_unchanged'
                elif 'identical_body_elsewhere' in profile['flags']:p['state']='duplicate_content'
                else:p['state']='technology_review_candidate'
        rows.append(p)
    return rows

def scan(store):
    with store.transaction():
        store.verify();return scan_in_transaction(store)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--db',required=True)
    sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('register');a.add_argument('component');a.add_argument('source_id')
    a=sub.add_parser('disable');a.add_argument('watch_id')
    sub.add_parser('scan');a=p.parse_args(argv)
    try:
        private_database(a.db)
        with Store(a.db) as store:
            owner_gate(store,'technology-'+a.command)
            result={'watch_id':register(store,a.component,a.source_id)} if a.command=='register' else {'event_id':disable(store,a.watch_id)} if a.command=='disable' else scan(store)
        print(json.dumps(result,indent=2));return 0
    except (ValueError,OSError,sqlite3.Error):
        print('Technology watch command refused.',file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
