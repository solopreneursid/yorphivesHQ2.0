"""YorpMind: local, owner-selected inference with durable compute reservations.
Model outputs are unverified drafts, never executable instructions.
"""
import hashlib
import fcntl
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import uuid
from .core import DomainError, canonical, required
from .flow import bounded_int, now_seconds
from .scheduler import Scheduler, DEFAULT_STORAGE_LIMIT

MAX_PROMPT = 4096
MAX_OUTPUT = 16384
MAX_MODELS = 8
DAILY_RUNS = 24
DAILY_CPU_SECONDS = 120
MAX_CPU_SECONDS = 30
MAX_WALL_SECONDS = 60
MAX_MEMORY_MIB = 2048
BUILTIN = {'id': 'memory-summary', 'backend': 'deterministic', 'version': 1,
           'capability': 'memory_summary', 'cpu_seconds': 1, 'wall_seconds': 5,
           'memory_mib': 128, 'license': 'internal', 'enabled': True}


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def artifact(path):
    p = Path(path).resolve(strict=True)
    if not p.is_file():
        raise DomainError('artifact must be a regular file')
    return {'path': str(p), 'sha256': file_hash(p)}


def sandbox_available():
    # External code is never admitted as root or in an uncapped process group.
    if os.name != 'posix' or os.geteuid() == 0 or not all(os.path.isfile(p) for p in ('/usr/bin/bwrap', '/usr/bin/prlimit')):
        return False
    try:
        group = next(line.split(':', 2)[2] for line in Path('/proc/self/cgroup').read_text().splitlines() if line.startswith('0::'))
        cg = (Path('/sys/fs/cgroup') / group.lstrip('/')).resolve()
        if not cg.is_relative_to('/sys/fs/cgroup'): return False
        memory = int((cg / 'memory.max').read_text().strip())
        pids = int((cg / 'pids.max').read_text().strip())
        quota, period = map(int, (cg / 'cpu.max').read_text().split())
        return 0 < memory <= 2560 * 1024**2 and 0 < pids <= 32 and 0 < quota <= period
    except (OSError, ValueError, StopIteration):
        return False


def run_isolated(spec, prompt):
    """Owner-enrolled static ELF runner; no host home, DB, network or shell.
    Runner contract: JSON on stdin; JSON {text: string} on stdout. No tools.
    Requires a working Linux bubblewrap installation; no insecure fallback.
    """
    if not sandbox_available():
        raise DomainError('local sandbox unavailable; inference disabled')
    # Stage exact verified bytes into a private directory to avoid a hash/exec race.
    with tempfile.TemporaryDirectory(prefix='yorpmind-') as d:
        root = Path(d)
        for key in ('runner', 'weights'):
            item = spec[key]
            dest = root / key
            # Hard admission limit before copying; external artifacts must fit local disk.
            source = Path(item['path'])
            if not source.is_file() or source.stat().st_size > (32 * 1024**2 if key == 'runner' else 2 * 1024**3):
                raise DomainError('artifact missing or exceeds admission limit')
            if shutil.disk_usage(root).free < source.stat().st_size + 64 * 1024**2:
                raise DomainError('insufficient temporary storage')
            shutil.copyfile(source, dest)
            if file_hash(dest) != item['sha256']:
                raise DomainError('artifact fingerprint changed')
            dest.chmod(0o500 if key == 'runner' else 0o400)
        # No host libraries exposed: a statically linked, owner-reviewed runner is required.
        cmd = ['/usr/bin/prlimit', f"--cpu={spec['cpu_seconds']}:{spec['cpu_seconds']}",
               f"--as={spec['memory_mib'] * 1024**2}", f'--fsize={MAX_OUTPUT}',
               '--nofile=32', '--core=0', '--', '/usr/bin/bwrap', '--unshare-all',
               '--die-with-parent', '--cap-drop', 'ALL', '--clearenv', '--setenv', 'LANG', 'C',
               '--ro-bind', str(root / 'runner'), '/runner', '--ro-bind', str(root / 'weights'), '/weights',
               '--dev', '/dev', '--proc', '/proc', '--chdir', '/', '--', '/runner']
        # Bounded regular files prevent unbounded stdout/stderr buffering.
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as inp:
            inp.write(canonical({'prompt': prompt, 'weights': '/weights', 'max_output_bytes': MAX_OUTPUT}).encode()); inp.seek(0)
            proc = subprocess.Popen(cmd, stdin=inp, stdout=out, stderr=err, env={'PATH': '/usr/bin:/bin'}, start_new_session=True, close_fds=True)
            try:
                proc.wait(timeout=spec['wall_seconds'])
            except BaseException:
                try: os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                proc.wait()
                raise
            if proc.returncode:
                raise DomainError('isolated runner failed')
            out.seek(0)
            raw = out.read(MAX_OUTPUT + 1)
        try:
            value = json.loads(raw)
            if len(raw) > MAX_OUTPUT or not isinstance(value, dict) or set(value) != {'text'}:
                raise ValueError('invalid envelope')
            return required(value['text'], 'model text', MAX_OUTPUT)
        except (ValueError, UnicodeError, TypeError) as exc:
            raise DomainError('invalid runner response') from exc


class Mind:
    def __init__(self, store):
        self.store = store

    def _models(self):
        result = {BUILTIN['id']: BUILTIN.copy()}
        for row in self.store.db.execute("SELECT kind,payload FROM events WHERE kind IN ('model_registered','model_disabled') ORDER BY seq"):
            p = json.loads(row['payload'])
            if row['kind'] == 'model_registered': result[p['id']] = p
            else: result[p['id']]['enabled'] = False
        return result

    def models(self):
        with self.store.transaction():
            self.store.verify()
            return list(self._models().values())

    def register(self, actor, model_id, runner, weights, license_text, *, cpu=10, wall=30, memory=512):
        actor = required(actor, 'operator', 128)
        model_id = required(model_id, 'model ID', 128)
        license_text = required(license_text, 'license declaration', 512)
        bounded_int(cpu, 'CPU seconds', 1, MAX_CPU_SECONDS)
        bounded_int(wall, 'wall seconds', 1, MAX_WALL_SECONDS)
        bounded_int(memory, 'memory MiB', 64, MAX_MEMORY_MIB)
        if not Path(runner).is_file() or not os.access(runner, os.X_OK):
            raise DomainError('runner must be an executable regular file')
        for path, limit in ((runner, 32 * 1024**2), (weights, 2 * 1024**3)):
            if not Path(path).is_file() or Path(path).stat().st_size > limit:
                raise DomainError('artifact missing or exceeds admission limit')
        r, w = artifact(runner), artifact(weights)
        with self.store.transaction():
            self.store.verify()
            models = self._models()
            if model_id == BUILTIN['id'] or model_id in models:
                raise DomainError('model ID already exists; use a new versioned ID')
            if len(models) - 1 >= MAX_MODELS:
                raise DomainError('model inventory limit reached')
            spec = {'id': model_id, 'backend': 'isolated_local', 'version': 1, 'capability': 'draft_analysis',
                    'runner': r, 'weights': w, 'license': license_text, 'cpu_seconds': cpu,
                    'wall_seconds': wall, 'memory_mib': memory, 'enabled': True}
            self.store.append('model_registered', actor, spec)
            return spec

    def disable(self, actor, model_id):
        with self.store.transaction():
            self.store.verify()
            model = self._models().get(model_id)
            if not model or not model['enabled'] or model_id == BUILTIN['id']:
                raise DomainError('unknown, disabled or built-in model')
            return self.store.append('model_disabled', actor, {'id': model_id})

    def _runs(self):
        runs = {}
        for row in self.store.db.execute("SELECT kind,payload FROM events WHERE kind IN ('inference_reserved','inference_finished') ORDER BY seq"):
            p = json.loads(row['payload'])
            if row['kind'] == 'inference_reserved': runs[p['run_id']] = p
            else: runs[p['run_id']].update(p)
        return runs

    @contextmanager
    def _execution_lock(self):
        # Kernel releases lock on process exit; no stale lock takeover while a job runs.
        path = str(self.store.path) + '.mind.lock'
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc: raise DomainError('another inference is running') from exc
            yield
        finally:
            os.close(fd)

    def infer(self, actor, model_id=BUILTIN['id'], prompt='Summarize organizational memory'):
        with self._execution_lock():
            return self._infer(actor, model_id, prompt)

    def _infer(self, actor, model_id, prompt):
        actor = required(actor, 'operator', 128)
        prompt = required(prompt, 'prompt', MAX_PROMPT)
        with self.store.transaction():
            self.store.verify()
            if Scheduler(self.store).storage_bytes() >= DEFAULT_STORAGE_LIMIT:
                raise DomainError('storage high-water threshold reached')
            spec = self._models().get(model_id)
            if not spec or not spec['enabled']:
                raise DomainError('unknown or disabled model')
            if spec['backend'] == 'isolated_local' and not sandbox_available():
                raise DomainError('local sandbox unavailable; inference disabled')
            # Built-in summary is grounded in current evidence state, not model reasoning.
            state = self.store.state() if spec['backend'] == 'deterministic' else None
            key = digest([spec, prompt, state])
            now = now_seconds()
            runs = self._runs()
            for run in runs.values():
                if run['key'] == key and run.get('state') == 'succeeded':
                    return {**run, 'cached': True}
            # At most one expensive inference at once. Abandoned reservations remain charged.
            if any(r['state'] == 'reserved' and r['expires_at'] > now for r in runs.values()):
                raise DomainError('another inference is reserved')
            recent = [r for r in runs.values() if r['started_at'] > now - 86400]
            if len(recent) >= DAILY_RUNS or sum(r['reserved_cpu_seconds'] for r in recent) + spec['cpu_seconds'] > DAILY_CPU_SECONDS:
                raise DomainError('daily inference reservation budget exhausted')
            rid = uuid.uuid4().hex
            reservation = {'run_id': rid, 'key': key, 'model_id': model_id, 'state': 'reserved',
                           'started_at': now, 'expires_at': now + 300, 'reserved_cpu_seconds': spec['cpu_seconds'],
                           'external_spend_paise': 0, 'prompt_sha256': digest(prompt)}
            self.store.append('inference_reserved', actor, reservation)
        start = time.monotonic()
        try:
            if state is not None:
                evidence, reviews, proposals = state
                output = canonical({'evidence': len(evidence), 'accepted': sum(r['verdict'] == 'accepted' for r in reviews.values()),
                                    'recommendations': len(proposals), 'requires_reassessment': sum(any(reviews.get(e, {}).get('verdict') != 'accepted' for e in p['evidence_ids']) for p in proposals.values())})
            else:
                output = run_isolated(spec, prompt)
            result = {'state': 'succeeded', 'output': output, 'assurance': 'deterministic_summary' if state is not None else 'unverified_model_draft'}
        except Exception as exc:
            result = {'state': 'failed', 'error': type(exc).__name__}
        with self.store.transaction():
            self.store.verify()
            if not self._models()[model_id]['enabled']:
                result = {'state': 'discarded', 'error': 'model disabled during execution'}
            finish = {'run_id': rid, **result, 'wall_seconds': round(time.monotonic() - start, 6)}
            self.store.append('inference_finished', actor, finish)
        return {**reservation, **finish, 'cached': False}

    def usage(self):
        with self.store.transaction():
            self.store.verify()
            now = now_seconds()
            recent = [r for r in self._runs().values() if r['started_at'] > now - 86400]
            return {'runs_reserved': len(recent), 'cpu_seconds_reserved': sum(r['reserved_cpu_seconds'] for r in recent),
                    'run_limit': DAILY_RUNS, 'cpu_seconds_limit': DAILY_CPU_SECONDS, 'external_spend_paise': 0,
                    'sandbox_prerequisites_satisfied': sandbox_available(), 'actual_energy_unmeasured': True}
