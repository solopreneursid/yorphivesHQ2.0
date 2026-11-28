"""Founder-only application and rollback of a reviewed workforce reduction.

No autonomous mutation. A fresh owner credential is checked inside the same
transaction as the version change. Rollback restores only the exact prior
configuration and never revives its old credentials or canceled jobs.
"""
import argparse
import json
import os
import secrets
import sqlite3
import sys
from .agents import Workforce, worker_state, _digest
from .core import Store, DomainError, required
from .restructuring import Restructuring
from .security import Reviewers, _owner, _matches, private_database, read_credential

def _authenticate(store, token):
    owner=_owner(store)
    if not owner or owner['uid']!=os.geteuid() or not _matches(owner,token):
        raise DomainError('current owner credential required')

def _config(worker):
    return {k:worker[k] for k in ('name','role','capabilities','pending_limit')}

def _change(store, worker, config):
    spec=Workforce._config(**config)
    token=secrets.token_urlsafe(32)
    next_worker={**spec,'worker_id':worker['worker_id'],'version':worker['version']+1,
                 'active':True,'credential_digest':_digest(token),'execution_mode':'trusted_deterministic_handlers'}
    store.append('worker_configured','local-os-owner',next_worker)
    Workforce(store)._cancel_pending(worker['worker_id'])
    return next_worker['version'],token

def apply(store, proposal_id, owner_token):
    with store.transaction():
        store.verify();_authenticate(store,owner_token)
        engine=Restructuring(store);proposals,reviews=engine._state()
        p=proposals.get(proposal_id);r=reviews.get(proposal_id)
        if not p or not r or r['verdict']!='accept' or not engine._current(p) or not Reviewers(store)._state().get(r['reviewer_id'],{}).get('active'):
            raise DomainError('current accepted restructuring proposal required')
        if store.db.execute("SELECT 1 FROM events WHERE kind='workforce_release' AND json_extract(payload,'$.proposal_id')=?",(proposal_id,)).fetchone():
            raise DomainError('proposal already applied')
        worker=worker_state(store)[p['worker_id']]
        before=_config(worker)
        after={**before,'capabilities':p['capabilities'],'pending_limit':p['pending_limit']}
        if not set(after['capabilities'])<=set(before['capabilities']) or after['pending_limit']>before['pending_limit'] or after==before:
            raise DomainError('not a strict reduction')
        version,token=_change(store,worker,after)
        release=store.append('workforce_release','local-os-owner',{'proposal_id':proposal_id,'worker_id':worker['worker_id'],'previous_version':worker['version'],'applied_version':version,'before':before,'after':after,'authorization':'explicit_owner'})
        return {'release_id':release,'worker_id':worker['worker_id'],'version':version,'credential':token,'authorization':'explicit_owner'}

def rollback(store, release_id, owner_token, rationale):
    rationale=required(rationale,'rollback rationale',2048)
    with store.transaction():
        store.verify();_authenticate(store,owner_token)
        row=store.db.execute("SELECT payload FROM events WHERE kind='workforce_release' AND event_id=?",(release_id,)).fetchone()
        if not row: raise DomainError('unknown release')
        p=json.loads(row['payload']);worker=worker_state(store).get(p['worker_id'])
        if not worker or not worker['active'] or worker['version']!=p['applied_version'] or _config(worker)!=p['after']:
            raise DomainError('worker changed since release; rollback refused')
        if store.db.execute("SELECT 1 FROM events WHERE kind='workforce_rollback' AND json_extract(payload,'$.release_id')=?",(release_id,)).fetchone():
            raise DomainError('already rolled back')
        version,token=_change(store,worker,p['before'])
        eid=store.append('workforce_rollback','local-os-owner',{'release_id':release_id,'worker_id':p['worker_id'],'restored_version':version,'rationale':rationale,'authorization':'explicit_owner'})
        return {'rollback_id':eid,'worker_id':p['worker_id'],'version':version,'credential':token,'authorization':'explicit_owner'}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',required=True)
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('apply');p.add_argument('proposal_id')
    p=sub.add_parser('rollback');p.add_argument('release_id');p.add_argument('rationale')
    a=parser.parse_args(argv)
    try:
        private_database(a.db)
        token=read_credential('Owner credential')
        with Store(a.db) as store:
            result=apply(store,a.proposal_id,token) if a.command=='apply' else rollback(store,a.release_id,token,a.rationale)
        print(json.dumps(result,indent=2));return 0
    except (DomainError,OSError,sqlite3.Error):
        print('Workforce release refused.',file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
