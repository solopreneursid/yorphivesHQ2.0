"""OS-local owner boundary; optional CLI credential, no remote access.
Direct library access is trusted and deliberately outside this CLI boundary.
"""
import os
import stat
from pathlib import Path
import secrets
import hashlib
import hmac
import getpass
import sys
import json
from .core import DomainError


def private_database(path, *, creating=False):
    os.umask(0o077)
    p = Path(path).expanduser().absolute()
    if p.is_symlink() or p.parent.is_symlink():
        raise DomainError('database and parent must not be symlinks')
    if creating and not p.parent.exists():
        p.parent.mkdir(parents=True, mode=0o700)
    if os.name != 'posix':
        raise DomainError('CLI private directory checks require a POSIX host')
    parent = p.parent.stat()
    if parent.st_uid != os.geteuid() or stat.S_IMODE(parent.st_mode) & 0o077:
        raise DomainError('database directory must be owner-only (chmod 700)')
    for suffix in ('', '-wal', '-shm'):
        f = Path(str(p) + suffix)
        if f.is_symlink(): raise DomainError('database sidecar must not be a symlink')
        if f.exists():
            st = f.stat()
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) & 0o077:
                raise DomainError('database files must be owner-only regular files (chmod 600)')


def _owner(store):
    row = store.db.execute("SELECT payload FROM events WHERE kind IN ('owner_enrolled','owner_rotated','owner_recovered') ORDER BY seq DESC LIMIT 1").fetchone()
    return json.loads(row['payload']) if row else None


def enroll_owner(store):
    with store.transaction():
        store.verify()
        if _owner(store): raise DomainError('owner credential already enrolled')
        token = secrets.token_urlsafe(32)
        store.append('owner_enrolled', 'local-os-owner', {'credential_digest': hashlib.sha256(token.encode()).hexdigest(), 'uid': os.geteuid()})
        return {'owner_credential': token, 'warning': 'retain privately; no CLI reset; trusted OS owner recovery required'}


def owner_gate(store, command):
    # Unattended scheduler and scoped worker submit use separate trusted OS / worker boundaries.
    if command in ('scheduler-tick', 'scheduler-run', 'worker-submit', 'research-tick'): return
    owner = _owner(store)
    if owner is None: raise DomainError('enroll owner first using owner-enroll')
    token = getpass.getpass('Owner credential: ') if sys.stdin.isatty() else sys.stdin.readline(130).rstrip('\r\n')
    if not 1 <= len(token) <= 128 or owner['uid'] != os.geteuid() or not hmac.compare_digest(owner['credential_digest'], hashlib.sha256(token.encode()).hexdigest()):
        raise DomainError('invalid owner credential')


def read_credential(label):
    return getpass.getpass(label + ': ') if sys.stdin.isatty() else sys.stdin.readline(130).rstrip('\r\n')


def _matches(record, token):
    return isinstance(token, str) and 1 <= len(token) <= 128 and hmac.compare_digest(record['credential_digest'], hashlib.sha256(token.encode()).hexdigest())


def rotate_owner(store, token):
    """Compare and rotate in one transaction; old credential cannot win a race."""
    with store.transaction():
        store.verify()
        record = _owner(store)
        if not record or record['uid'] != os.geteuid() or not _matches(record, token):
            raise DomainError('invalid owner credential')
        replacement = secrets.token_urlsafe(32)
        store.append('owner_rotated', 'local-os-owner', {'credential_digest': hashlib.sha256(replacement.encode()).hexdigest(), 'uid': os.geteuid()})
        return {'owner_credential': replacement, 'warning': 'previous credential revoked; store securely'}


class Reviewers:
    """Credential-backed reviewer identities; not a claim of independent human expertise."""
    def __init__(self, store): self.store = store

    def _state(self):
        records = {}
        for row in self.store.db.execute("SELECT kind,payload FROM events WHERE kind IN ('reviewer_enrolled','reviewer_revoked') ORDER BY seq"):
            p = json.loads(row['payload'])
            if row['kind'] == 'reviewer_enrolled': records[p['reviewer_id']] = p
            else: records[p['reviewer_id']]['active'] = False
        return records

    def enroll(self, name):
        from .core import required
        name = required(name, 'reviewer name', 128)
        with self.store.transaction():
            self.store.verify()
            records = self._state()
            if len(records) >= 32 or any(r['name'].casefold() == name.casefold() and r['active'] for r in records.values()):
                raise DomainError('reviewer inventory full or active duplicate name')
            token = secrets.token_urlsafe(32)
            rid = 'reviewer:' + secrets.token_hex(16)
            self.store.append('reviewer_enrolled', 'local-os-owner', {'reviewer_id': rid, 'name': name, 'active': True,
                              'credential_digest': hashlib.sha256(token.encode()).hexdigest()})
            return {'reviewer_id': rid, 'reviewer_credential': token}

    def revoke(self, rid):
        with self.store.transaction():
            self.store.verify()
            if not self._state().get(rid, {}).get('active'): raise DomainError('unknown or inactive reviewer')
            return self.store.append('reviewer_revoked', 'local-os-owner', {'reviewer_id': rid})

    def review(self, rid, token, evidence_id, verdict, rationale):
        from .core import required
        rationale = required(rationale, 'rationale')
        if verdict not in ('accepted', 'rejected'): raise DomainError('invalid review verdict')
        with self.store.transaction():
            self.store.verify()
            reviewer = self._state().get(rid)
            if not reviewer or not reviewer['active'] or not _matches(reviewer, token): raise DomainError('invalid reviewer credential')
            evidence = self.store.state()[0].get(evidence_id)
            if not evidence: raise DomainError('unknown evidence')
            if evidence['actor'].casefold() in (rid.casefold(), reviewer['name'].casefold()): raise DomainError('self review prohibited')
            from .flow import now_seconds
            from datetime import datetime
            recent = self.store.db.execute("SELECT ts FROM events WHERE kind='review' AND actor=? ORDER BY seq DESC LIMIT 24", (rid,)).fetchall()
            if sum(datetime.fromisoformat(row['ts']).timestamp() > now_seconds() - 86400 for row in recent) >= 24:
                raise DomainError('reviewer daily quota exhausted')
            return self.store.append('review', rid, {'evidence_id': evidence_id, 'verdict': verdict, 'rationale': rationale,
                'assurance': 'authenticated_reviewer_attestation', 'independence_verified': False})


def _recovery(store):
    row = store.db.execute("SELECT kind,payload FROM events WHERE kind IN ('owner_recovery_enrolled','owner_recovered','owner_rotated') ORDER BY seq DESC LIMIT 1").fetchone()
    return json.loads(row['payload']) if row and row['kind'] == 'owner_recovery_enrolled' else None


def enroll_recovery(store, owner_token):
    with store.transaction():
        store.verify()
        record = _owner(store)
        if not record or record['uid'] != os.geteuid() or not _matches(record, owner_token):
            raise DomainError('invalid owner credential')
        token = secrets.token_urlsafe(32)
        store.append('owner_recovery_enrolled', 'local-os-owner', {'credential_digest': hashlib.sha256(token.encode()).hexdigest(), 'uid': os.geteuid()})
        return {'recovery_credential': token, 'warning': 'store offline separately; previous recovery credential revoked'}


def recover_owner(store, recovery_token):
    with store.transaction():
        store.verify()
        record = _recovery(store)
        if not record or record['uid'] != os.geteuid() or not _matches(record, recovery_token):
            raise DomainError('invalid or absent recovery credential')
        token = secrets.token_urlsafe(32)
        store.append('owner_recovered', 'local-os-owner', {'credential_digest': hashlib.sha256(token.encode()).hexdigest(), 'uid': os.geteuid()})
        return {'owner_credential': token, 'warning': 'previous owner and recovery credentials revoked; enroll new recovery credential'}
