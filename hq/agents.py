"""YorpAgents: owner-managed, versioned workforce and scoped task submission.

The trusted host owns this interface and the database. A bearer credential
never grants database, shell, administrative or arbitrary code access.
"""
import hashlib
import hmac
import json
import secrets
import uuid
from .core import DomainError, decision, required
from .flow import Flow, HANDLERS, bounded_int, now_seconds, MAX_DELAY_SECONDS
from . import flow

MAX_ACTIVE_WORKERS = 16
MAX_WORKER_PENDING = 8
MAX_WORKER_PRIORITY = 3
MAX_WORKER_DAILY_TASKS = 24
DAY_SECONDS = 86400


def _digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def _public(worker):
    return {k: v for k, v in worker.items() if k != 'credential_digest'}


def worker_state(store):
    workers = {}
    for row in store.db.execute("SELECT kind,payload FROM events WHERE kind IN ('worker_configured','worker_suspended') ORDER BY seq"):
        p = json.loads(row['payload'])
        if row['kind'] == 'worker_configured':
            workers[p['worker_id']] = p
        else:
            workers[p['worker_id']]['active'] = False
    return workers


def job_authorized(store, job):
    """Run inside the same transaction as the trusted task handler."""
    if 'worker_id' not in job:
        return True
    worker = worker_state(store).get(job['worker_id'])
    return bool(worker and worker['active'] and worker['version'] == job.get('worker_version')
                and job['kind'] in worker['capabilities'] and job['priority'] <= MAX_WORKER_PRIORITY
                and job['cost_paise'] == 0)


class Workforce:
    def __init__(self, store):
        self.store = store

    @staticmethod
    def _config(name, role, capabilities, pending_limit):
        name = required(name, 'worker name', 128)
        role = required(role, 'worker role', 512)
        if not isinstance(capabilities, (list, tuple)) or not capabilities or len(capabilities) > len(HANDLERS):
            raise DomainError('provide one or more registered task capabilities')
        if any(not isinstance(k, str) or k not in HANDLERS or not decision(HANDLERS[k][0], 0)[0] for k in capabilities):
            raise DomainError('worker capability not permitted')
        if len(set(capabilities)) != len(capabilities):
            raise DomainError('duplicate worker capability')
        bounded_int(pending_limit, 'worker pending limit', 1, MAX_WORKER_PENDING)
        return {'name': name, 'role': role, 'capabilities': sorted(capabilities), 'pending_limit': pending_limit}

    def _cancel_pending(self, worker_id):
        for job in Flow(self.store)._state().values():
            if job.get('worker_id') == worker_id and job['state'] == 'pending':
                self.store.append('task_failed', 'yorpflow', {'task_id': job['task_id'],
                    'state': 'canceled', 'attempts': job['attempts'], 'error': 'worker configuration changed'})

    def configure(self, actor, name, role, capabilities, *, pending_limit=2, worker_id=None):
        """Trusted owner only. New generation invalidates old credentials and pending tasks."""
        actor = required(actor, 'operator label', 128)
        spec = self._config(name, role, capabilities, pending_limit)
        token = secrets.token_urlsafe(32)
        with self.store.transaction():
            self.store.verify()
            workers = worker_state(self.store)
            if worker_id is None:
                worker_id = str(uuid.uuid4())
                previous = None
            else:
                previous = workers.get(required(worker_id, 'worker ID', 128))
                if previous is None:
                    raise DomainError('unknown worker')
            active = [w for w in workers.values() if w['active'] and w['worker_id'] != worker_id]
            if len(active) >= MAX_ACTIVE_WORKERS:
                raise DomainError('active worker limit reached')
            if any(w['name'].casefold() == spec['name'].casefold() for w in active):
                raise DomainError('active worker name already exists')
            worker = {**spec, 'worker_id': worker_id, 'version': previous['version'] + 1 if previous else 1,
                      'active': True, 'credential_digest': _digest(token), 'execution_mode': 'trusted_deterministic_handlers'}
            self.store.append('worker_configured', actor, worker)
            if previous:
                self._cancel_pending(worker_id)
        return {**_public(worker), 'credential': token}

    def suspend(self, actor, worker_id):
        actor = required(actor, 'operator label', 128)
        worker_id = required(worker_id, 'worker ID', 128)
        with self.store.transaction():
            self.store.verify()
            worker = worker_state(self.store).get(worker_id)
            if not worker or not worker['active']:
                raise DomainError('unknown or inactive worker')
            event_id = self.store.append('worker_suspended', actor, {'worker_id': worker_id, 'version': worker['version']})
            self._cancel_pending(worker_id)
            return event_id

    def submit(self, worker_id, credential, kind, key, *, priority=0, delay=0, cost_paise=0):
        """The only worker-facing mutation; no actor or executable payload accepted."""
        worker_id = required(worker_id, 'worker ID', 128)
        if not isinstance(credential, str) or not 1 <= len(credential) <= 128:
            raise DomainError('invalid worker credential')
        kind = required(kind, 'task kind', 128)
        key = required(key, 'idempotency key', 128)
        bounded_int(priority, 'worker priority', 0, MAX_WORKER_PRIORITY)
        bounded_int(delay, 'delay', 0, MAX_DELAY_SECONDS)
        with self.store.transaction():
            self.store.verify()
            worker = worker_state(self.store).get(worker_id)
            if not worker or not worker['active'] or not hmac.compare_digest(worker['credential_digest'], _digest(credential)):
                raise DomainError('invalid worker credential')
            if kind not in worker['capabilities'] or kind not in HANDLERS:
                raise DomainError('worker capability not permitted')
            allowed, reason = decision(HANDLERS[kind][0], cost_paise)
            if not allowed:
                raise DomainError(reason)
            jobs = Flow(self.store)._state()
            scoped_key = 'worker:' + _digest(json.dumps([worker_id, worker['version'], key], separators=(',', ':')))
            spec = {'kind': kind, 'key': scoped_key, 'priority': priority, 'delay': delay,
                    'cost_paise': cost_paise, 'requested_by': 'worker:' + worker_id,
                    'worker_id': worker_id, 'worker_version': worker['version']}
            for job in jobs.values():
                if job['key'] == scoped_key:
                    if any(job.get(k) != v for k, v in spec.items()):
                        raise DomainError('idempotency key already used with different task specification')
                    return {'task_id': job['task_id'], 'created': False}
            pending = [j for j in jobs.values() if j['state'] == 'pending']
            if len(pending) >= flow.MAX_PENDING:
                raise DomainError('pending task limit reached')
            if sum(j.get('worker_id') == worker_id for j in pending) >= worker['pending_limit']:
                raise DomainError('worker pending limit reached')
            now = now_seconds()
            # Count submissions across generations to prevent quota reset on rotation.
            recent = sum(j.get('worker_id') == worker_id and
                         j.get('submitted_at', j['due_at'] - j['delay']) > now - DAY_SECONDS
                         for j in jobs.values())
            if recent >= MAX_WORKER_DAILY_TASKS:
                raise DomainError('worker rolling daily task limit reached')
            eid = self.store.append('task_queued', spec['requested_by'], {**spec, 'due_at': now + delay, 'submitted_at': now})
            return {'task_id': eid, 'created': True}

    def list(self):
        """Trusted operator view: task outcomes, not fabricated AI performance."""
        with self.store.transaction():
            self.store.verify()
            jobs = Flow(self.store)._state()
            result = []
            for worker in worker_state(self.store).values():
                assigned = [j for j in jobs.values() if j.get('worker_id') == worker['worker_id']]
                counts = {state: sum(j['state'] == state for j in assigned)
                          for state in ('pending', 'succeeded', 'dead_letter', 'canceled')}
                result.append({**_public(worker), 'lifetime_task_counts': counts,
                    'handler_attempts': sum(j['attempts'] for j in assigned)})
            return result
