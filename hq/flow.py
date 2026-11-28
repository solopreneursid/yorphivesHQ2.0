"""YorpFlow: durable queue for atomic, local, side-effect-free work."""
from datetime import datetime, timezone
from .core import DomainError, decision, required
import json

MAX_PENDING = 100
MAX_BATCH = 20
MAX_ATTEMPTS = 3
MAX_DELAY_SECONDS = 30 * 24 * 3600


def _integrity(store):
    return store.verify()


def _memory_summary(store):
    evidence, reviews, proposals = store.state()
    return {'evidence_count': len(evidence),
            'accepted': sum(r['verdict'] == 'accepted' for r in reviews.values()),
            'recommendations': len(proposals),
            'needs_reassessment': [key for key, p in proposals.items()
                                   if any(reviews.get(e, {}).get('verdict') != 'accepted'
                                          for e in p['evidence_ids'])]}


def _intelligence_review(store):
    from .coordination import review_in_transaction
    return review_in_transaction(store)


# Static trusted registry, not configurable from task payloads. No I/O handlers.
HANDLERS = {'integrity_check': ('observe', _integrity),
            'memory_summary': ('analyze', _memory_summary),
            'intelligence_review': ('analyze', _intelligence_review)}


def now_seconds():
    return int(datetime.now(timezone.utc).timestamp())


def bounded_int(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise DomainError(f'{name} must be an integer between {low} and {high}')
    return value


class Flow:
    def __init__(self, store):
        self.store = store

    def _state(self):
        jobs = {}
        for row in self.store.db.execute("SELECT event_id,kind,payload FROM events WHERE kind IN ('task_queued','task_succeeded','task_failed') ORDER BY seq"):
            kind = row['kind']
            if kind == 'task_queued':
                p = json.loads(row['payload'])
                jobs[row['event_id']] = {**p, 'task_id': row['event_id'],
                                         'state': 'pending', 'attempts': 0}
            elif kind in ('task_succeeded', 'task_failed'):
                p = json.loads(row['payload'])
                job = jobs[p['task_id']]
                job.update({k: v for k, v in p.items() if k != 'task_id'})
        return jobs

    def list(self):
        with self.store.transaction():
            self.store.verify()
            return list(self._state().values())

    def enqueue(self, actor, kind, key, *, priority=0, delay=0, cost_paise=0):
        actor = required(actor, 'actor', 128)
        key = required(key, 'idempotency key', 128)
        kind = required(kind, 'task kind', 128)
        bounded_int(priority, 'priority', 0, 9)
        bounded_int(delay, 'delay', 0, MAX_DELAY_SECONDS)
        action = HANDLERS[kind][0] if kind in HANDLERS else 'unknown'
        auth = self.store.authorize(actor, action, cost_paise)
        if not auth['allowed']:
            raise DomainError(auth['reason'])
        with self.store.transaction():
            self.store.verify()
            jobs = self._state()
            spec = {'kind': kind, 'key': key, 'priority': priority, 'delay': delay,
                    'cost_paise': cost_paise, 'requested_by': actor}
            for job in jobs.values():
                if job['key'] == key:
                    if any(job[k] != v for k, v in spec.items()):
                        raise DomainError('idempotency key already used with different task specification')
                    return {'task_id': job['task_id'], 'created': False}
            if sum(j['state'] == 'pending' for j in jobs.values()) >= MAX_PENDING:
                raise DomainError('pending task limit reached')
            eid = self.store.append('task_queued', actor, {**spec, 'due_at': now_seconds() + delay})
            return {'task_id': eid, 'created': True}

    def run(self, limit=1):
        bounded_int(limit, 'batch limit', 1, MAX_BATCH)
        results = []
        for _ in range(limit):
            result = self._run_one()
            if result is None:
                break
            results.append(result)
        return results

    def _run_one(self):
        # BEGIN IMMEDIATE serializes workers. Work and completion share one
        # transaction; process death rolls back the entire attempt. No leases
        # needed until long-running or external side effects are introduced.
        with self.store.transaction():
            self.store.verify()
            now = now_seconds()
            jobs = [j for j in self._state().values()
                    if j['state'] == 'pending' and j['due_at'] <= now]
            if not jobs:
                return None
            job = min(jobs, key=lambda j: (-j['priority'], j['due_at'], j['task_id']))
            attempts = job['attempts'] + 1
            result = {'task_id': job['task_id'], 'attempts': attempts}
            handler = HANDLERS.get(job['kind'])
            allowed, reason = decision(handler[0] if handler else 'unknown', job['cost_paise'])
            # Recheck worker generation and capability at dispatch, not just submission.
            from .agents import job_authorized
            if job.get('assignment') == 'owner_authorized_schedule':
                from .scheduler import Scheduler
                schedule = Scheduler(self.store)._state().get(job.get('schedule_id'))
                if not schedule or not schedule['active'] or not schedule.get('assign_worker'):
                    allowed, reason = False, 'schedule authority expired'
            if not job_authorized(self.store, job):
                allowed, reason = False, 'worker authority expired'
            if not allowed:
                result.update(state='dead_letter', error=reason)
                kind = 'task_failed'
            else:
                try:
                    output = handler[1](self.store)
                except Exception as exc:
                    # Do not persist exception text: it could include secrets.
                    result.update(state='dead_letter' if attempts >= MAX_ATTEMPTS else 'pending',
                                  error=type(exc).__name__, due_at=now + 30 * 2 ** (attempts - 1))
                    kind = 'task_failed'
                else:
                    result.update(state='succeeded', output=output, error=None)
                    kind = 'task_succeeded'
            self.store.append(kind, 'yorpflow', result)
            return result
