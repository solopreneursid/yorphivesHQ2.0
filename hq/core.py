"""Local-only governance, evidence registry and tamper-evident journal."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import sqlite3
import uuid

GENESIS = '0' * 64
POLICY = {'version': 1, 'maximum_autonomy': 2, 'external_budget_inr_paise': 0,
          'allowed_actions': {'observe': 0, 'analyze': 1, 'recommend': 2},
          'network_execution': False, 'external_execution': False}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS events (
 seq INTEGER PRIMARY KEY, event_id TEXT NOT NULL UNIQUE, ts TEXT NOT NULL,
 kind TEXT NOT NULL, actor TEXT NOT NULL, payload TEXT NOT NULL,
 previous_hash TEXT NOT NULL, hash TEXT NOT NULL UNIQUE
);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
 BEGIN SELECT RAISE(ABORT, 'append-only journal'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
 BEGIN SELECT RAISE(ABORT, 'append-only journal'); END;
'''

class DomainError(ValueError):
    pass

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)

def required(value, name, limit=10000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise DomainError(f'{name} must be nonempty text of at most {limit} characters')
    return value.strip()

def decision(action, cost_paise):
    if type(cost_paise) is not int or cost_paise < 0:
        raise DomainError('cost must be a nonnegative integer in INR paise')
    if cost_paise > POLICY['external_budget_inr_paise']:
        return False, 'external spending prohibited'
    if action not in POLICY['allowed_actions']:
        return False, 'action not in A0–A2 allowlist'
    return True, 'local record-only action permitted; no external execution'

class Store:
    def __init__(self, path, *, create=False):
        self.path = Path(path).resolve()
        if create:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        if create and self.path.exists():
            create = False  # Never initialize a pre-existing database.
        if not create and not self.path.is_file():
            raise DomainError('database missing; run init first')
        self.db = sqlite3.connect(self.path.as_uri() + ('?mode=rwc' if create else '?mode=rw'), uri=True, timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        try:
            if not create:
                self.verify()
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA synchronous=FULL')
            if create:
                self.db.executescript(SCHEMA)
                with self.transaction():
                    if not self.db.execute('SELECT 1 FROM events LIMIT 1').fetchone():
                        self.append('genesis', 'system', {'project': 'yorphivesHQ2.0', 'policy': POLICY})
            self.verify()
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise

    def rows(self):
        return [dict(r) for r in self.db.execute('SELECT * FROM events ORDER BY seq')]

    @staticmethod
    def digest(row):
        return sha256(canonical({k: v for k, v in row.items() if k != 'hash'}).encode()).hexdigest()

    def verify(self):
        # Stream records rather than materializing the entire journal in memory.
        previous = GENESIS
        count = 0
        for seq, row in enumerate(self.db.execute('SELECT * FROM events ORDER BY seq'), 1):
            row = dict(row)
            if row['seq'] != seq or row['previous_hash'] != previous or self.digest(row) != row['hash']:
                raise DomainError(f'journal integrity failure at sequence {seq}')
            if seq == 1:
                first = json.loads(row['payload'])
                if row['kind'] != 'genesis' or first != {'project': 'yorphivesHQ2.0', 'policy': POLICY}:
                    raise DomainError('incorrect project or unsupported policy version')
            previous = row['hash']
            count = seq
        if not count:
            raise DomainError('empty journal')
        return {'events': count, 'head_hash': previous}

    def append(self, kind, actor, payload):
        if not self.db.in_transaction:
            raise RuntimeError('append requires transaction')
        last = self.db.execute('SELECT seq, hash FROM events ORDER BY seq DESC LIMIT 1').fetchone()
        row = {'seq': last['seq'] + 1 if last else 1, 'event_id': str(uuid.uuid4()),
               'ts': datetime.now(timezone.utc).isoformat(), 'kind': kind,
               'actor': required(actor, 'actor', 128), 'payload': canonical(payload),
               'previous_hash': last['hash'] if last else GENESIS}
        row['hash'] = self.digest(row)
        self.db.execute('INSERT INTO events(seq,event_id,ts,kind,actor,payload,previous_hash,hash) VALUES (:seq,:event_id,:ts,:kind,:actor,:payload,:previous_hash,:hash)', row)
        return row['event_id']

    def state(self):
        evidence, reviews, proposals = {}, {}, {}
        for event in self.db.execute("SELECT event_id,kind,actor,payload FROM events WHERE kind IN ('evidence','review','recommendation') ORDER BY seq"):
            data = json.loads(event['payload'])
            if event['kind'] == 'evidence':
                evidence[event['event_id']] = {**data, 'actor': event['actor']}
            elif event['kind'] == 'review':
                reviews[data['evidence_id']] = {**data, 'actor': event['actor']}
            elif event['kind'] == 'recommendation':
                proposals[event['event_id']] = data
        return evidence, reviews, proposals

    def add_evidence(self, actor, source, observation):
        payload = {'source': required(source, 'source', 2048), 'observation': required(observation, 'observation'), 'origin': 'operator_supplied', 'verification': 'unreviewed'}
        with self.transaction():
            self.verify()
            return self.append('evidence', actor, payload)

    def review(self, actor, evidence_id, verdict, rationale):
        actor = required(actor, 'actor', 128)
        if verdict not in ('accepted', 'rejected'):
            raise DomainError('invalid review verdict')
        with self.transaction():
            self.verify()
            evidence, reviews, _ = self.state()
            if actor.casefold().startswith('reviewer:'):
                raise DomainError('reserved reviewer identity; use authenticated review')
            if evidence_id not in evidence:
                raise DomainError('unknown evidence')
            if evidence[evidence_id].get('origin') == 'public_https_excerpt' or reviews.get(evidence_id, {}).get('assurance') == 'authenticated_reviewer_attestation':
                raise DomainError('authenticated reviewer required')
            if actor.casefold() == evidence[evidence_id]['actor'].casefold():
                raise DomainError('reviewer label must differ from contributor label')
            return self.append('review', actor, {'evidence_id': evidence_id, 'verdict': verdict,
                               'rationale': required(rationale, 'rationale'), 'assurance': 'operator_attestation_not_authenticated'})

    def recommend(self, actor, title, thesis, counterargument, evidence_ids):
        if not evidence_ids or len(evidence_ids) != len(set(evidence_ids)):
            raise DomainError('provide one or more distinct evidence IDs')
        with self.transaction():
            self.verify()
            _, reviews, _ = self.state()
            if any(reviews.get(eid, {}).get('verdict') != 'accepted' for eid in evidence_ids):
                raise DomainError('all referenced evidence must have an accepted review')
            return self.append('recommendation', actor, {'title': required(title, 'title', 256),
                'thesis': required(thesis, 'thesis'), 'counterargument': required(counterargument, 'counterargument'),
                'evidence_ids': evidence_ids, 'status': 'proposal_only', 'authorization': 'none'})

    def authorize(self, actor, action, cost_paise):
        action = required(action, 'action', 128)
        allowed, reason = decision(action, cost_paise)
        with self.transaction():
            self.verify()
            event_id = self.append('policy_decision', actor, {'action': action, 'cost_paise': cost_paise,
                'allowed': allowed, 'reason': reason, 'executed': False})
        return {'event_id': event_id, 'allowed': allowed, 'reason': reason, 'executed': False}

    def status(self):
        with self.transaction():
            integrity = self.verify()
            evidence, reviews, proposals = self.state()
            return {'project': 'yorphivesHQ2.0', 'policy': POLICY, **integrity,
                'evidence_count': len(evidence), 'accepted_evidence_count': sum(r['verdict'] == 'accepted' for r in reviews.values()),
                'recommendation_count': len(proposals), 'recommendations_needing_reassessment': [pid for pid, p in proposals.items() if any(reviews.get(eid, {}).get('verdict') != 'accepted' for eid in p['evidence_ids'])],
                'inference': 'local_deterministic_available_optional_isolated_runner', 'scheduler': 'local_atomic_queue_recurring_scheduler_optional', 'external_services': [], 'research_scope': 'separate_owner_triggered_exact_https_get; no worker or scheduler network access'}

    def export(self, destination):
        with self.transaction():
            self.verify()
            payload = {'format_version': 1, 'events': self.rows()}
        with Path(destination).open('x', encoding='utf-8') as handle:
            handle.write(canonical(payload) + '\n')

    def backup(self, destination):
        self.verify()
        dest = Path(destination).resolve()
        with dest.open('xb'):
            pass
        try:
            target = sqlite3.connect(dest)
            try:
                self.db.backup(target)
            finally:
                target.close()
            with Store(dest) as verified:
                return verified.verify()
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
