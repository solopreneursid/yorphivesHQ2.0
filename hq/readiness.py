"""Read-only local host preflight. Presence checks are not isolation tests."""
import argparse
import json
import os
import platform
from pathlib import Path
import shutil
import sqlite3
import stat
import sys


def assess(path):
    path = Path(path).expanduser().absolute()
    checks = {}
    def check(name, ok, detail):
        checks[name] = {'state': 'pass' if ok else 'blocked', 'detail': detail}
    check('linux', platform.system() == 'Linux', platform.system())
    check('python', sys.version_info >= (3, 12), platform.python_version())
    check('non_root', hasattr(os, 'geteuid') and os.geteuid() != 0, 'dedicated non-root user required')
    try:
        with sqlite3.connect(':memory:') as db:
            check('sqlite_json', db.execute("SELECT json_extract('{\"a\":1}', '$.a')").fetchone()[0] == 1, sqlite3.sqlite_version)
    except sqlite3.Error:
        check('sqlite_json', False, 'SQLite JSON functions unavailable')
    for tool in ('bwrap', 'prlimit', 'systemctl', 'ssh'):
        check(tool, shutil.which(tool) is not None, 'executable presence only')
    check('cgroup_v2', Path('/sys/fs/cgroup/cgroup.controllers').is_file(), 'presence only; effective quotas unverified')
    try:
        directory = path.parent
        # Do not create state or follow symlinks in the state path.
        symlink = any(p.is_symlink() for p in (path, *path.parents))
        st = directory.stat()
        private = not symlink and stat.S_ISDIR(st.st_mode) and st.st_uid == os.geteuid() and not stat.S_IMODE(st.st_mode) & 0o077
        for suffix in ('', '-wal', '-shm'):
            f = Path(str(path) + suffix)
            if f.is_symlink(): private = False
            elif f.exists():
                s = f.stat()
                private = private and stat.S_ISREG(s.st_mode) and s.st_uid == os.geteuid() and not stat.S_IMODE(s.st_mode) & 0o077
        check('private_state', bool(private), 'owner-only state directory and files; no symlinks')
        disk = shutil.disk_usage(directory).free
    except (OSError, AttributeError):
        check('private_state', False, 'state directory unavailable or unsupported'); disk = None
    try:
        mem = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    except (OSError, ValueError, StopIteration, IndexError):
        mem = None
    return {'checks': checks, 'resources': {'logical_cpu_count': os.cpu_count(), 'available_memory_bytes': mem, 'available_disk_bytes': disk},
            'preflight_passed': all(c['state'] == 'pass' for c in checks.values()),
            'production_ready': False, 'unverified': ['actual model inference', 'sandbox isolation', 'effective cgroup and disk quotas', 'energy measurement', 'service restart and recovery', 'remote SSH access', 'live HTTPS research'], 'authorization': 'none'}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', required=True)
    a = p.parse_args(argv)
    report = assess(a.db)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report['preflight_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
