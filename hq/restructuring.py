"""Version-bound, least-privilege workforce restructuring proposals. Advisory only."""
import argparse
import json
import sqlite3
import sys
from .agents import worker_state
from .core import Store, DomainError, required, decision
from .flow import Flow, HANDLERS, bounded_int, now_seconds
from .security import Reviewers, _matches, owner_gate, private_database, read_credential

MAX_PROPOSALS = 64
WINDOW = 7 * 86400


def metrics(store, worker):
    now = now_seconds()
    rows = [j for j in Flow(store)._state().values()
            if j.get('worker_id') == worker['worker_id'] and j.get('worker_version') == worker['version']
            and j['state'] in ('succeeded', 'dead_letter')
            and now - WINDOW <= j.get('submitted_at', j['due_at'] - j['delay']) <= now]
    return {'terminal_tasks': len(rows), 'dead_letters': sum(j['state'] == 'dead_letter' for j in rows),
            'task_ids': sorted(j['task_id'] for j in rows)}


class Restructuring:
    def __init__(self, store): self.store = store

    def _state(self):
        proposals, reviews = {}, {}
        for r in self.store.db.execute("SELECT event_id,kind,payload FROM events WHERE kind IN ('restructure_proposal','restructure_review') ORDER BY seq"):
            p = json.loads(r['payload'])
            if r['kind'] == 'restructure_proposal': proposals[r['event_id']] = p
            else: reviews[p['proposal_id']] = p
        return proposals, reviews

    def propose(self, worker_id, capabilities, pending_limit, rationale):
        rationale = required(rationale, 'rationale', 2048)
        bounded_int(pending_limit, 'pending limit', 1, 8)
        if not isinstance(capabilities, list) or not capabilities or any(not isinstance(c, str) for c in capabilities) or len(set(capabilities)) != len(capabilities):
            raise DomainError('distinct existing capabilities required')
        with self.store.transaction():
            self.store.verify(); w = worker_state(self.store).get(worker_id)
            if not w or not w['active']: raise DomainError('active worker required')
            if not set(capabilities) <= set(w['capabilities']) or any(c not in HANDLERS or not decision(HANDLERS[c][0], 0)[0] for c in capabilities):
                raise DomainError('capability expansion prohibited')
            if pending_limit > w['pending_limit'] or (pending_limit == w['pending_limit'] and set(capabilities) == set(w['capabilities'])):
                raise DomainError('proposal must strictly reduce capabilities or workload without expansion')
            m = metrics(self.store, w)
            if m['terminal_tasks'] < 3 or 2*m['dead_letters'] < m['terminal_tasks']:
                raise DomainError('insufficient observed failures for restructuring proposal')
            proposals, _ = self._state()
            if len(proposals) >= MAX_PROPOSALS or any(p['worker_id'] == worker_id and p['worker_version'] == w['version'] and p['observations'] == m for p in proposals.values()):
                raise DomainError('proposal inventory full or duplicate observations')
            return self.store.append('restructure_proposal', 'local-os-owner', {'worker_id':worker_id, 'worker_version':w['version'], 'capabilities':sorted(capabilities), 'pending_limit':pending_limit, 'rationale':rationale, 'observations':m, 'authorization':'none'})

    def _current(self, p):
        w = worker_state(self.store).get(p['worker_id'])
        return bool(w and w['active'] and w['version'] == p['worker_version'] and metrics(self.store, w) == p['observations'])

    def review(self, proposal_id, reviewer_id, token, verdict, rationale):
        if verdict not in ('accept','reject'): raise DomainError('invalid verdict')
        rationale = required(rationale, 'rationale', 2048)
        with self.store.transaction():
            self.store.verify(); proposals, reviews = self._state(); p = proposals.get(proposal_id)
            reviewer = Reviewers(self.store)._state().get(reviewer_id)
            if not reviewer or not reviewer['active'] or not _matches(reviewer, token): raise DomainError('invalid reviewer credential')
            if not p or not self._current(p) or proposal_id in reviews: raise DomainError('unknown, stale or already reviewed proposal')
            return self.store.append('restructure_review', reviewer_id, {'proposal_id':proposal_id, 'reviewer_id':reviewer_id, 'verdict':verdict, 'rationale':rationale, 'authorization':'none'})

    def list(self):
        with self.store.transaction():
            self.store.verify(); proposals, reviews = self._state(); reviewers = Reviewers(self.store)._state(); out=[]
            releases={}
            rolled=set()
            for event in self.store.db.execute("SELECT event_id,kind,payload FROM events WHERE kind IN ('workforce_release','workforce_rollback') ORDER BY seq"):
                data=json.loads(event['payload'])
                if event['kind']=='workforce_release':releases[data['proposal_id']]=event['event_id']
                else:rolled.add(data['release_id'])
            for pid,p in proposals.items():
                r=reviews.get(pid)
                state='awaiting_review'
                if not self._current(p) or (r and not reviewers.get(r['reviewer_id'],{}).get('active')): state='reassessment_required'
                elif r: state='founder_review_recommended' if r['verdict']=='accept' else 'rejected'
                release_id=releases.get(pid)
                if release_id:state='rolled_back_by_owner' if release_id in rolled else 'applied_by_owner'
                out.append({'proposal_id':pid, **p, 'review':r, 'state':state, 'executed':bool(release_id),'release_id':release_id})
            return out


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--db',required=True)
    sub=parser.add_subparsers(dest='command',required=True); sub.add_parser('list')
    p=sub.add_parser('propose'); p.add_argument('worker_id'); p.add_argument('pending_limit',type=int); p.add_argument('rationale'); p.add_argument('capabilities',nargs='+')
    p=sub.add_parser('review'); p.add_argument('proposal_id'); p.add_argument('reviewer_id'); p.add_argument('verdict',choices=['accept','reject']); p.add_argument('rationale')
    a=parser.parse_args(argv)
    try:
        private_database(a.db)
        with Store(a.db) as store:
            owner_gate(store,'restructuring-'+a.command); engine=Restructuring(store)
            if a.command=='list': result=engine.list()
            elif a.command=='propose': result={'proposal_id':engine.propose(a.worker_id,a.capabilities,a.pending_limit,a.rationale)}
            else: result={'review_id':engine.review(a.proposal_id,a.reviewer_id,read_credential('Reviewer credential'),a.verdict,a.rationale)}
        print(json.dumps(result,indent=2)); return 0
    except (DomainError,OSError,sqlite3.Error) as exc:
        print(str(exc),file=sys.stderr); return 1


if __name__=='__main__': raise SystemExit(main())
