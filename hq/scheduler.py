"""YorpFlow recurring local scheduling; no network or arbitrary execution."""
from pathlib import Path
import json
import time
import uuid
from .core import DomainError, decision, required
from .flow import Flow, HANDLERS, bounded_int, now_seconds
from . import flow

MAX_SCHEDULES = 32
MIN_INTERVAL = 60
MAX_INTERVAL = 30 * 86400
DEFAULT_STORAGE_LIMIT = 64 * 1024 * 1024


class Scheduler:
    def __init__(self, store):
        self.store = store

    def _state(self):
        schedules = {}
        for row in self.store.db.execute("SELECT event_id,kind,payload FROM events WHERE kind IN ('schedule_created','schedule_paused','schedule_dispatched') ORDER BY seq"):
            kind = row['kind']
            if kind not in ('schedule_created', 'schedule_paused', 'schedule_dispatched'):
                continue
            payload = json.loads(row['payload'])
            if kind == 'schedule_created':
                schedules[row['event_id']] = {**payload, 'schedule_id': row['event_id'], 'active': True}
            elif kind == 'schedule_paused':
                schedules[payload['schedule_id']]['active'] = False
            else:
                schedules[payload['schedule_id']]['next_due'] = payload['next_due']
        return schedules

    def list(self):
        with self.store.transaction():
            self.store.verify()
            return list(self._state().values())

    def add(self, actor, name, kind, interval, *, priority=0, assign_worker=False):
        actor = required(actor, 'actor', 128)
        name = required(name, 'schedule name', 128)
        bounded_int(interval, 'interval seconds', MIN_INTERVAL, MAX_INTERVAL)
        bounded_int(priority, 'priority', 0, 9)
        if kind not in HANDLERS or not decision(HANDLERS[kind][0], 0)[0]:
            raise DomainError('schedule handler not permitted')
        if type(assign_worker) is not bool or (assign_worker and (kind != 'intelligence_review' or priority > 3)):
            raise DomainError('workforce routing requires intelligence_review and priority <= 3')
        with self.store.transaction():
            self.store.verify()
            active = [s for s in self._state().values() if s['active']]
            if any(s['name'].casefold() == name.casefold() for s in active):
                raise DomainError('active schedule name already exists')
            if len(active) >= MAX_SCHEDULES:
                raise DomainError('active schedule limit reached')
            return self.store.append('schedule_created', actor, {
                'name': name, 'kind': kind, 'interval': interval, 'priority': priority,
                'next_due': now_seconds(), 'cost_paise': 0, 'assign_worker': assign_worker})

    def pause(self, actor, schedule_id):
        actor = required(actor, 'actor', 128)
        with self.store.transaction():
            self.store.verify()
            schedule = self._state().get(schedule_id)
            if not schedule or not schedule['active']:
                raise DomainError('unknown or inactive schedule')
            return self.store.append('schedule_paused', actor, {'schedule_id': schedule_id})

    def dispatch(self):
        """Atomically advance schedules and enqueue at most one job per schedule.

        Missed intervals coalesce. Pending/retrying work suppresses new instances.
        Queue saturation leaves the schedule due for a later cycle.
        """
        with self.store.transaction():
            self.store.verify()
            now = now_seconds()
            jobs = Flow(self.store)._state()
            pending = [j for j in jobs.values() if j['state'] == 'pending']
            active_jobs = {j.get('schedule_id') for j in pending}
            due = sorted((s for s in self._state().values() if s['active'] and s['next_due'] <= now),
                         key=lambda s: (-s['priority'], s['next_due'], s['schedule_id']))
            results = []
            for s in due:
                sid = s['schedule_id']
                if sid in active_jobs or len(pending) >= flow.MAX_PENDING:
                    continue
                handler = HANDLERS.get(s['kind'])
                if not handler or not decision(handler[0], s['cost_paise'])[0]:
                    raise DomainError('scheduled handler no longer authorized')
                # Advance from original cadence, not from execution time.
                steps = (now - s['next_due']) // s['interval'] + 1
                key = 'schedule:' + sid + ':' + str(s['next_due']) + ':' + uuid.uuid4().hex
                spec = {'kind': s['kind'], 'key': key, 'priority': s['priority'],
                        'delay': 0, 'cost_paise': 0, 'requested_by': 'yorpflow',
                        'due_at': now, 'schedule_id': sid}
                if s.get('assign_worker'):
                    from .coordination import select_worker
                    worker = select_worker(self.store, s['kind'], jobs, s['priority'])
                    if worker is None:
                        continue  # no eligible capacity; leave schedule due
                    spec.update(worker_id=worker['worker_id'], worker_version=worker['version'],
                                submitted_at=now, assignment='owner_authorized_schedule')
                task_id = self.store.append('task_queued', 'yorpflow', spec)
                jobs[task_id] = {**spec, 'task_id':task_id, 'state':'pending', 'attempts':0}
                self.store.append('schedule_dispatched', 'yorpflow', {
                    'schedule_id': sid, 'task_id': task_id,
                    'next_due': s['next_due'] + steps * s['interval'],
                    'coalesced_intervals': steps - 1})
                pending.append(spec)
                results.append(task_id)
            return results

    def storage_bytes(self):
        total = 0
        for suffix in ('', '-wal', '-shm'):
            try:
                total += Path(str(self.store.path) + suffix).stat().st_size
            except FileNotFoundError:
                pass
        return total

    def cycle(self, *, batch=4, storage_limit=DEFAULT_STORAGE_LIMIT):
        bounded_int(batch, 'batch', 1, flow.MAX_BATCH)
        bounded_int(storage_limit, 'storage limit bytes', 1, 1024**4)
        wall, cpu = time.monotonic(), time.process_time()
        dispatched, completed = [], []
        stop_reason = None
        if self.storage_bytes() >= storage_limit:
            stop_reason = 'storage_high_water'
        else:
            dispatched = self.dispatch()
            for _ in range(batch):
                if self.storage_bytes() >= storage_limit:
                    stop_reason = 'storage_high_water'
                    break
                result = Flow(self.store).run(1)
                if not result:
                    break
                completed.extend(result)
        return {'dispatched': dispatched, 'attempts': completed, 'stop_reason': stop_reason,
                'storage_bytes': self.storage_bytes(), 'cpu_seconds': round(time.process_time() - cpu, 6),
                'wall_seconds': round(time.monotonic() - wall, 6), 'authorized_external_spend_paise': 0}

    def serve(self, *, seconds=300, poll=60, batch=4, storage_limit=DEFAULT_STORAGE_LIMIT, emit=None):
        """Bounded foreground runner. OS supervision is optional, not required."""
        bounded_int(seconds, 'run duration', 1, 86400)
        bounded_int(poll, 'poll interval', 5, 3600)
        bounded_int(batch, 'batch', 1, flow.MAX_BATCH)
        bounded_int(storage_limit, 'storage limit bytes', 1, 1024**4)
        deadline = time.monotonic() + seconds
        cycles = attempts = dispatched = 0
        reason = 'duration_elapsed'
        while time.monotonic() < deadline:
            result = self.cycle(batch=batch, storage_limit=storage_limit)
            cycles += 1
            attempts += len(result['attempts'])
            dispatched += len(result['dispatched'])
            if emit and (result['attempts'] or result['dispatched'] or result['stop_reason']):
                emit(result)
            if result['stop_reason']:
                reason = result['stop_reason']
                break
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(poll, remaining))
        return {'cycles': cycles, 'attempts': attempts, 'dispatched': dispatched, 'stop_reason': reason}
