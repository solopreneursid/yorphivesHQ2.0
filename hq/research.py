"""Bounded public research; exact owner enrollment and optional explicit automation."""
import fcntl
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import uuid
from contextlib import contextmanager
from urllib.parse import urlsplit, urlunsplit
from .core import DomainError, required, canonical
from .flow import now_seconds
from .scheduler import Scheduler, DEFAULT_STORAGE_LIMIT

MAX_BYTES = 256 * 1024
MAX_EXCERPT = 4000
MAX_SOURCES = 16
DAILY_FETCHES = 8
MIN_INTERVAL = 6 * 3600
WALL_SECONDS = 15


def validate_url(value):
    value = required(value, 'URL', 2048)
    if not value.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in value) or '\\' in value:
        raise DomainError('URL must be ASCII without whitespace or backslashes')
    try:
        p = urlsplit(value)
        host = p.hostname
        if (p.scheme != 'https' or not host or p.username is not None or p.password is not None
                or p.port not in (None, 443) or p.fragment or p.query or not re.fullmatch(r'[a-z0-9.-]+', host)
                or len(host) > 253 or '.' not in host or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in host.split('.'))):
            raise ValueError('invalid URL')
        try: ipaddress.ip_address(host)
        except ValueError: pass
        else: raise ValueError('IP literal')
        return urlunsplit(('https', host, p.path or '/', '', ''))
    except ValueError as exc:
        raise DomainError('only public HTTPS hostnames, port 443, no credentials, query or fragment') from exc


def public_addresses(host):
    answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    if not answers or len(answers) > 32:
        raise DomainError('missing or excessive DNS answers')
    addresses = []
    for family, _, _, _, addr in answers:
        if family not in (socket.AF_INET, socket.AF_INET6): raise DomainError('unsupported address family')
        ip = ipaddress.ip_address(addr[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                or getattr(ip, 'ipv4_mapped', None) or getattr(ip, 'scope_id', None)):
            raise DomainError('DNS resolved to a non-public address')
        addresses.append((family, addr))
    ipv4 = [answer for answer in addresses if answer[0] == socket.AF_INET]
    if not ipv4: raise DomainError('public IPv4 required by initial collector policy')
    return ipv4


class PinnedHTTPS(http.client.HTTPSConnection):
    def connect(self):
        family, addr = public_addresses(self.host)[0]
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect(addr)  # numeric, already validated; no second DNS lookup
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


def header_value(value):
    return value if isinstance(value, str) and len(value) <= 512 and all(32 <= ord(c) < 127 for c in value) else None


def fetch(url, etag=None, modified=None):
    """Executed in a dedicated short-lived trusted subprocess by collect()."""
    p = urlsplit(validate_url(url))
    conn = PinnedHTTPS(p.hostname, port=443, timeout=5, context=ssl.create_default_context())
    headers = {'User-Agent': 'YorphivesHQ2.0-Research/0.6 (bounded public research)', 'Accept': 'text/plain, application/json, text/html', 'Accept-Encoding': 'identity', 'Connection': 'close'}
    if header_value(etag): headers['If-None-Match'] = etag
    if header_value(modified): headers['If-Modified-Since'] = modified
    try:
        conn.request('GET', p.path or '/', headers=headers)
        response = conn.getresponse()
        if response.status == 304 and (header_value(etag) or header_value(modified)):
            return {'state': 'unchanged', 'status': 304, 'bytes': 0}
        if response.status != 200: raise DomainError(f'HTTP status {response.status}; no redirects followed')
        mime = response.getheader('Content-Type', '').split(';')[0].strip().lower()
        if mime not in ('text/plain', 'application/json', 'text/html'): raise DomainError('unsupported media type')
        if response.getheader('Content-Encoding', 'identity').lower() != 'identity': raise DomainError('compressed content refused')
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES: raise DomainError('response exceeds byte limit')
        # Raw markup is inert text, never rendered or evaluated. Retain exact body digest and a bounded excerpt.
        excerpt = raw.decode('utf-8', errors='replace')[:MAX_EXCERPT].strip()
        if not excerpt: raise DomainError('empty response')
        return {'state': 'collected', 'status': 200, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
                'excerpt': excerpt, 'media_type': mime, 'etag': header_value(response.getheader('ETag')),
                'modified': header_value(response.getheader('Last-Modified'))}
    finally:
        conn.close()


def fetch_bounded(url, etag, modified):
    # No shell, no proxy support, no database or credentials passed to child.
    result = subprocess.run([sys.executable, '-m', 'hq.research'], input=canonical({'url': url, 'etag': etag, 'modified': modified}),
                            text=True, capture_output=True, timeout=WALL_SECONDS, check=False,
                            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'})
    if result.returncode: raise DomainError('fetch failed: ' + result.stderr[:200].strip())
    if len(result.stdout) > 65536: raise DomainError('invalid collector envelope')
    return json.loads(result.stdout)


def automation_state(store):
    row=store.db.execute("SELECT event_id,payload FROM events WHERE kind='research_automation' ORDER BY seq DESC LIMIT 1").fetchone()
    return {'enabled':False,'generation':None} if row is None else {'enabled':json.loads(row['payload'])['enabled'],'generation':row['event_id']}


class Research:
    def __init__(self, store): self.store = store

    def _state(self):
        sources, runs = {}, {}
        for row in self.store.db.execute("SELECT kind,payload FROM events WHERE kind IN ('research_source','research_disabled','research_reserved','research_finished') ORDER BY seq"):
            p = json.loads(row['payload'])
            if row['kind'] == 'research_source': sources[p['source_id']] = p
            elif row['kind'] == 'research_disabled': sources[p['source_id']]['enabled'] = False
            elif row['kind'] == 'research_reserved': runs[p['run_id']] = p
            else: runs[p['run_id']].update(p)
        return sources, runs

    def register(self, actor, url, rationale):
        url = validate_url(url)
        rationale = required(rationale, 'source enrollment rationale', 1000)
        with self.store.transaction():
            self.store.verify()
            sources, _ = self._state()
            if len(sources) >= MAX_SOURCES or any(s['url'] == url for s in sources.values()): raise DomainError('source inventory full or duplicate URL')
            spec = {'source_id': uuid.uuid4().hex, 'url': url, 'rationale': rationale, 'enabled': True,
                    'authority': 'owner_enrolled_exact_public_https_get', 'cost_paise': 0}
            self.store.append('research_source', actor, spec)
            return spec

    def disable(self, actor, source_id):
        with self.store.transaction():
            self.store.verify()
            if not self._state()[0].get(source_id, {}).get('enabled'): raise DomainError('unknown or disabled source')
            return self.store.append('research_disabled', actor, {'source_id': source_id})

    def status(self):
        with self.store.transaction():
            self.store.verify()
            sources, runs = self._state()
            recent = [r for r in runs.values() if r['started_at'] > now_seconds() - 86400]
            return {'sources': list(sources.values()), 'attempts_reserved_24h': len(recent), 'attempt_limit': DAILY_FETCHES,
                    'max_response_bytes': MAX_BYTES, 'reserved_body_bytes_24h': len(recent)*MAX_BYTES,
                    'network_scope': 'exact_owner_enrolled_only', 'automation':automation_state(self.store), 'external_spend_paise': 0}

    @contextmanager
    def _lock(self):
        fd = os.open(str(self.store.path) + '.research.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc: raise DomainError('research collection already running') from exc
            yield
        finally: os.close(fd)

    def set_automation(self, enabled):
        if type(enabled) is not bool: raise DomainError('invalid automation setting')
        with self.store.transaction():
            self.store.verify()
            if automation_state(self.store)['enabled'] == enabled: return automation_state(self.store)
            self.store.append('research_automation','local-os-owner',{'enabled':enabled,'scope':'exact owner-enrolled HTTPS sources only','cost_paise':0})
            return automation_state(self.store)

    def collect(self, actor, source_id, *, automatic=False):
        actor = required(actor, 'owner', 128)
        with self._lock():
            with self.store.transaction():
                self.store.verify()
                authorization = automation_state(self.store) if automatic else None
                if automatic and not authorization['enabled']: raise DomainError('research automation disabled')
                sources, runs = self._state()
                source = sources.get(source_id)
                if not source or not source['enabled']: raise DomainError('unknown or disabled source')
                if Scheduler(self.store).storage_bytes() >= DEFAULT_STORAGE_LIMIT: raise DomainError('storage high-water threshold reached')
                now = now_seconds()
                if sum(r['started_at'] > now - 86400 for r in runs.values()) >= DAILY_FETCHES: raise DomainError('daily research budget exhausted')
                past = [r for r in runs.values() if r['source_id'] == source_id]
                if past and now - past[-1]['started_at'] < MIN_INTERVAL: raise DomainError('source cooldown active')
                last = next((r for r in reversed(past) if r.get('state') in ('collected','duplicate')), {})
                run = {'run_id': uuid.uuid4().hex, 'source_id': source_id, 'started_at': now, 'state': 'reserved', 'reserved_bytes': MAX_BYTES}
                self.store.append('research_reserved', actor, run)
            try:
                fetched = fetch_bounded(source['url'], last.get('etag'), last.get('modified'))
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                fetched = {'state': 'failed', 'error': type(exc).__name__ + ': ' + str(exc)[:200]}
            with self.store.transaction():
                self.store.verify()
                if (automatic and automation_state(self.store) != authorization) or not self._state()[0][source_id]['enabled']:
                    fetched = {'state': 'discarded', 'reason': 'source or automation authority changed during collection'}
                if fetched.get('state') == 'collected':
                    if any(r.get('sha256') == fetched['sha256'] for r in past):
                        fetched['state'] = 'duplicate'
                    else:
                        fetched['evidence_id'] = self.store.append('evidence', 'yorpresearch', {
                            'source': source['url'], 'observation': fetched['excerpt'], 'origin': 'public_https_excerpt',
                            'verification': 'unreviewed', 'source_id': source_id, 'body_sha256': fetched['sha256'],
                            'body_bytes': fetched['bytes'], 'media_type': fetched['media_type'], 'retrieved_at': now_seconds(),
                            'limitations': 'bounded UTF-8 excerpt; full response not retained; source claims not verified'})
                    fetched.pop('excerpt', None)
                self.store.append('research_finished', actor, {'run_id': run['run_id'], **fetched})
                return {'run_id': run['run_id'], **fetched}


if __name__ == '__main__':
    try:
        request = json.loads(sys.stdin.read(8192))
        print(canonical(fetch(request['url'], request.get('etag'), request.get('modified'))))
    except (OSError, ValueError, http.client.HTTPException, KeyError) as exc:
        print(type(exc).__name__ + ': ' + str(exc)[:160], file=sys.stderr)
        raise SystemExit(1)
