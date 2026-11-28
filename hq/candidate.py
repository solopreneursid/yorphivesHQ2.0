"""Bounded offline executable comparisons. No production writes or promotion authority."""
import fcntl
import hashlib
import os
from pathlib import Path
import signal
import subprocess
import tempfile
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from .core import DomainError
from .evolution import Evolution, fingerprint, MAX_ARTIFACT
from .mind import sandbox_available
from .flow import now_seconds
from .scheduler import Scheduler, DEFAULT_STORAGE_LIMIT

DAILY_COMPARISONS=4
MAX_IO=4096

@contextmanager
def comparison_lock(store):
    fd=os.open(str(store.path)+'.candidate.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        try: fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc: raise DomainError('another candidate comparison is running') from exc
        yield
    finally: os.close(fd)


def prerequisites():
    return sandbox_available() and os.path.isfile('/usr/bin/time')


def run_fixture(path, pinned, fixture, expected):
    if not prerequisites(): raise DomainError('candidate sandbox prerequisites unavailable')
    with tempfile.TemporaryDirectory(prefix='hq-candidate-') as d:
        root=Path(d); executable=root/'candidate'; metrics=root/'metrics'
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            import stat
            if not stat.S_ISREG(os.fstat(fd).st_mode): raise DomainError('candidate must be regular file')
            with os.fdopen(fd,'rb',closefd=False) as src, executable.open('xb') as out:
                total=0
                for chunk in iter(lambda:src.read(1024*1024),b''):
                    total+=len(chunk)
                    if total>MAX_ARTIFACT: raise DomainError('candidate exceeds admission limit')
                    out.write(chunk)
        finally: os.close(fd)
        if fingerprint(executable)!=pinned: raise DomainError('candidate artifact changed')
        executable.chmod(0o500)
        cmd=['/usr/bin/time','-f','%U %S %M','-o',str(metrics),'/usr/bin/prlimit','--cpu=5:5','--as=268435456','--fsize=16384','--nofile=32','--core=0','--','/usr/bin/bwrap','--unshare-all','--die-with-parent','--cap-drop','ALL','--clearenv','--setenv','LANG','C','--ro-bind',str(executable),'/candidate','--dev','/dev','--proc','/proc','--chdir','/','--','/candidate']
        with tempfile.TemporaryFile() as inp,tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
            inp.write(fixture.encode());inp.seek(0)
            proc=subprocess.Popen(cmd,stdin=inp,stdout=out,stderr=err,env={'PATH':'/usr/bin:/bin'},start_new_session=True,close_fds=True)
            try: proc.wait(timeout=10)
            except BaseException:
                try: os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                proc.wait();raise
            if proc.returncode: raise DomainError('isolated candidate failed')
            out.seek(0); response=out.read(MAX_IO+1)
        if len(response)>MAX_IO: raise DomainError('candidate output exceeds budget')
        try:
            user,system,rss=metrics.read_text().strip().split(); cpu=int((Decimal(user)+Decimal(system))*1000); peak=int(rss)
            if cpu<0 or peak<=0: raise ValueError()
        except (ValueError,InvalidOperation,OverflowError) as exc: raise DomainError('invalid benchmark metrics') from exc
        return {'fixture_passed':response==expected.encode(),'cpu_ms':cpu,'peak_kib':peak,'output_sha256':hashlib.sha256(response).hexdigest()}


def compare(store,cid,baseline,candidate,fixture,expected):
    for v in (fixture,expected):
        if not isinstance(v,str) or len(v.encode())>MAX_IO: raise DomainError('fixture and expected output limited to 4096 UTF-8 bytes')
    if not prerequisites(): raise DomainError('candidate sandbox prerequisites unavailable; no execution attempted')
    base,new=fingerprint(baseline),fingerprint(candidate)
    with comparison_lock(store):
        with store.transaction():
            store.verify(); candidates,_,_,decisions,_=Evolution(store)._state(); p=candidates.get(cid)
            if not p or cid in decisions or p['baseline']!=base or p['candidate']!=new: raise DomainError('unknown, closed or changed candidate')
            if Scheduler(store).storage_bytes()>=DEFAULT_STORAGE_LIMIT: raise DomainError('storage high-water threshold reached')
            recent=store.db.execute("SELECT count(*) FROM events WHERE kind='candidate_test_reserved' AND json_extract(payload,'$.started_at')>?",(now_seconds()-86400,)).fetchone()[0]
            if recent>=DAILY_COMPARISONS: raise DomainError('daily comparison budget exhausted')
            rid=store.append('candidate_test_reserved','local-os-owner',{'candidate_id':cid,'started_at':now_seconds(),'fixture_sha256':hashlib.sha256(fixture.encode()).hexdigest(),'expected_sha256':hashlib.sha256(expected.encode()).hexdigest(),'baseline':base,'candidate':new,'external_spend_paise':0})
        try:
            a=run_fixture(baseline,base,fixture,expected); b=run_fixture(candidate,new,fixture,expected)
            result={'state':'measured','baseline':a,'candidate':b,'both_passed':a['fixture_passed'] and b['fixture_passed'],'cpu_regression':b['cpu_ms']>a['cpu_ms'],'memory_regression':b['peak_kib']>a['peak_kib']}
        except (OSError,DomainError,subprocess.SubprocessError) as exc: result={'state':'failed','error':type(exc).__name__}
        with store.transaction():
            store.verify(); result.update(reservation_id=rid,candidate_id=cid,authorization='none',assurance='single_owner_defined_fixture_not_security_assessment',promotion_authorized=False)
            eid=store.append('candidate_test_finished','local-os-owner',result)
        return {'event_id':eid,**result}
