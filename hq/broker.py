"""Optional local Unix socket worker ingress; never exposes the owner API."""
import json
import os
from pathlib import Path
import socket
import stat
import time
from .agents import Workforce
from .core import DomainError, Store, canonical
from .flow import bounded_int
from .security import Reviewers

MAX_REQUEST = 4096


def request(store, raw):
    try:
        if len(raw) > MAX_REQUEST:
            raise DomainError('request too large')
        obj = json.loads(raw)
        if isinstance(obj, dict) and obj.get('action') == 'review':
            if set(obj) != {'action', 'reviewer_id', 'credential', 'evidence_id', 'verdict', 'rationale'}:
                raise DomainError('invalid review envelope')
            result = Reviewers(store).review(obj['reviewer_id'], obj['credential'], obj['evidence_id'], obj['verdict'], obj['rationale'])
            return {'ok': True, 'result': {'event_id': result}}
        required = {'worker_id', 'credential', 'kind', 'key'}
        optional = {'priority', 'delay'}
        if not isinstance(obj, dict) or not required <= obj.keys() or not obj.keys() <= required | optional:
            raise DomainError('invalid request envelope')
        result = Workforce(store).submit(**obj)
        return {'ok': True, 'result': result}
    except (ValueError, TypeError, UnicodeError):
        return {'ok': False, 'error': 'request denied'}


def handle(conn, store):
    conn.settimeout(2)
    deadline = time.monotonic() + 2
    data = bytearray()
    try:
        while b'\n' not in data and len(data) <= MAX_REQUEST:
            remaining = deadline - time.monotonic()
            if remaining <= 0: return
            conn.settimeout(remaining)
            part = conn.recv(min(1024, MAX_REQUEST + 1 - len(data)))
            if not part: break
            data.extend(part)
        if not data.endswith(b'\n') or data.count(b'\n') != 1:
            response = {'ok': False, 'error': 'request denied'}
        else:
            response = request(store, bytes(data[:-1]))
        conn.settimeout(1)
        conn.sendall((canonical(response) + '\n').encode())
    except (OSError, TimeoutError):
        return


def serve(store, socket_path, *, seconds=300, max_requests=1000):
    bounded_int(seconds, 'broker duration', 1, 86400)
    bounded_int(max_requests, 'broker requests', 1, 100000)
    path = Path(socket_path).absolute()
    parent = path.parent.stat()
    if path.parent.is_symlink() or parent.st_uid != os.geteuid() or stat.S_IMODE(parent.st_mode) & 0o027:
        raise DomainError('socket parent must be owned by broker and not group-writable or accessible to others (0750 or 0700)')
    if path.exists() or path.is_symlink():
        raise DomainError('socket path already exists; operator must inspect stale socket')
    count = 0
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(path))
        try:
            path.chmod(0o660)
            server.listen(8)
            deadline = time.monotonic() + seconds
            while count < max_requests and time.monotonic() < deadline:
                server.settimeout(min(1, max(0.001, deadline - time.monotonic())))
                try: conn, _ = server.accept()
                except TimeoutError: continue
                with conn: handle(conn, store)
                count += 1
        finally:
            path.unlink(missing_ok=True)
    return {'requests_handled': count}
