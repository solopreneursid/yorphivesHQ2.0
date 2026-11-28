"""Reproduce an exact trusted Git commit into a new private staging directory.

No network, installation, root actions, execution of staged code or overwrite.
The caller must supply a trusted full commit SHA and run tests independently.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path,PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile

MAX_ARCHIVE=16*1024*1024
MAX_FILES=512
MANIFEST='.hq2-release-manifest.json'

def _git(repo,*args):
    env={**os.environ,'GIT_OPTIONAL_LOCKS':'0','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':os.devnull}
    # Do not allow ambient Git directory/index overrides.
    for key in tuple(env):
        if key.startswith('GIT_') and key not in ('GIT_OPTIONAL_LOCKS','GIT_CONFIG_NOSYSTEM','GIT_CONFIG_GLOBAL'):
            env.pop(key)
    return subprocess.run(['git','-C',str(repo),*args],capture_output=True,check=True,timeout=30,env=env).stdout

def _sha(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-f0-9]{40}',value):raise ValueError('full lowercase Git SHA required')
    return value

def _relative(name):
    p=PurePosixPath(name)
    if not name or p.is_absolute() or any(x in ('..','.') for x in name.split('/')) or p.as_posix()==MANIFEST:
        raise ValueError('unsafe archive path')
    return p

def _manifest(dest,commit):
    records={}
    for f in sorted(dest.rglob('*')):
        if f.is_symlink():raise ValueError('symlink in staged release')
        rel=f.relative_to(dest).as_posix()
        if rel==MANIFEST:
            if not f.is_file():raise ValueError('invalid root manifest')
            continue
        if f.is_file():
            if len(records)>=MAX_FILES or f.stat().st_size>MAX_ARCHIVE:raise ValueError('staged release exceeds budget')
            records[rel]=hashlib.sha256(f.read_bytes()).hexdigest()
        elif not f.is_dir():raise ValueError('nonregular release entry')
    return {'format':1,'commit':commit,'files':records}

def prepare(repo,destination,commit):
    commit=_sha(commit);repo=Path(repo).absolute();dest=Path(destination).absolute()
    if dest.exists() or dest.is_symlink() or any(p.is_symlink() for p in dest.parents):raise ValueError('new non-symlink staging directory required')
    if _git(repo,'rev-parse','--verify',commit+'^{commit}').decode().strip()!=commit:raise ValueError('commit mismatch')
    # Git archive contains tracked source only, not working-tree secrets or .git.
    raw=_git(repo,'archive','--format=tar',commit)
    if len(raw)>MAX_ARCHIVE:raise ValueError('archive exceeds release budget')
    dest.mkdir(mode=0o700)
    try:
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as tar:
            members=tar.getmembers()
            if len(members)>MAX_FILES:raise ValueError('archive entry limit')
            for m in members:
                rel=_relative(m.name)
                if not (m.isdir() or m.isfile()):raise ValueError('only regular files and directories permitted')
                target=dest.joinpath(*rel.parts)
                if m.isdir():target.mkdir(mode=0o700,parents=True,exist_ok=True);continue
                target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                f=tar.extractfile(m)
                if f is None:raise ValueError('missing archive file')
                with f,target.open('xb') as out:shutil.copyfileobj(f,out,length=65536)
                target.chmod(0o600)
        payload=_manifest(dest,commit)
        with (dest/MANIFEST).open('x',encoding='utf-8') as f:json.dump(payload,f,sort_keys=True)
        (dest/MANIFEST).chmod(0o600)
        return {'state':'source_staged','commit':commit,'files':len(payload['files']),'tests_executed':False,'installed':False}
    except BaseException:
        shutil.rmtree(dest)
        raise

def verify(destination,commit):
    commit=_sha(commit);dest=Path(destination).absolute();m=dest/MANIFEST
    if any(p.is_symlink() for p in (dest,*dest.parents)) or m.is_symlink() or not m.is_file() or m.stat().st_size>MAX_ARCHIVE:raise ValueError('invalid manifest')
    expected=json.loads(m.read_text())
    if expected!=_manifest(dest,commit):raise ValueError('staged source differs from manifest')
    return {'state':'manifest_matches','commit':commit,'files':len(expected['files']),'independent_provenance_verified':False,'installed':False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    s=p.add_subparsers(dest='command',required=True)
    q=s.add_parser('prepare');q.add_argument('repo');q.add_argument('destination');q.add_argument('commit')
    q=s.add_parser('verify');q.add_argument('destination');q.add_argument('commit')
    a=p.parse_args(argv)
    try:
        r=prepare(a.repo,a.destination,a.commit) if a.command=='prepare' else verify(a.destination,a.commit)
        print(json.dumps(r,indent=2));return 0
    except (OSError,ValueError,tarfile.TarError,subprocess.SubprocessError):
        print('Release staging or verification refused.',file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
