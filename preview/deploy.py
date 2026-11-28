"""Explicitly authorized preview deployment; no runtime secrets/data or paid bindings."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

WORKER='yorphives-hq2-preview'

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None


def request(url,method='GET',body=None,headers=None):
    with build_opener(NoRedirect()).open(Request(url,data=body,method=method,headers=headers or {}),timeout=20) as response:
        data=response.read(1024*1024+1)
        if len(data)>1024*1024: raise ValueError('response too large')
        return data


def payload(code):
    boundary='hq2-'+secrets.token_hex(24)
    meta=json.dumps({'main_module':'worker.js','compatibility_date':'2026-11-28','bindings':[]}).encode()
    def part(name,data,mime,filename=''):
        return (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"{filename}\r\nContent-Type: {mime}\r\n\r\n'.encode()+data+b'\r\n')
    return (part('metadata',meta,'application/json')+part('worker.js',code,'application/javascript+module','; filename="worker.js"')+f'--{boundary}--\r\n'.encode(),f'multipart/form-data; boundary={boundary}')


def verify_preview(url,release):
    html=request(url).decode('utf-8')
    if f'v{release}' not in html or 'Preview only.' not in html or 'No private business data' not in html:
        raise ValueError('preview content does not match expected release or safety labels')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--release',required=True);parser.add_argument('--sha256',required=True);parser.add_argument('--apply',action='store_true');args=parser.parse_args(argv)
    if not re.fullmatch(r'\d+\.\d+\.\d+',args.release) or not re.fullmatch(r'[a-f0-9]{64}',args.sha256):parser.error('invalid release or digest')
    code=Path(__file__).with_name('worker.js').read_bytes()
    if len(code)>64*1024 or hashlib.sha256(code).hexdigest()!=args.sha256 or f'v{args.release}'.encode() not in code:parser.error('preview source does not match pinned release')
    if not args.apply:
        print(json.dumps({'state':'validated_local_only','sha256':args.sha256,'release':args.release}));return 0
    account=os.getenv('HQ2_CF_ACCOUNT_ID','');token=os.getenv('HQ2_CF_PREVIEW_TOKEN','');subdomain=os.getenv('HQ2_CF_SUBDOMAIN','')
    if not re.fullmatch(r'[a-f0-9]{32}',account) or not token or not re.fullmatch(r'[a-z0-9-]+',subdomain):parser.error('dedicated preview credentials and account subdomain required')
    url=f'https://api.cloudflare.com/client/v4/accounts/{account}/workers/scripts/{WORKER}'; headers={'Authorization':'Bearer '+token}
    try:
        # Existing Worker only. Do not create resources or activate subdomains automatically.
        state=json.loads(request(url+'/subdomain',headers=headers))
        if not state.get('success') or not state.get('result',{}).get('enabled'):raise ValueError('existing preview is not enabled')
        body,ctype=payload(code);r=json.loads(request(url,'PUT',body,{**headers,'Content-Type':ctype}))
        if not r.get('success'):raise ValueError('Cloudflare rejected upload')
        print(json.dumps({'state':'uploaded','deployment_id':r.get('result',{}).get('deployment_id')}),flush=True)
        verify_preview(f'https://{WORKER}.{subdomain}.workers.dev/',args.release)
        print(json.dumps({'state':'http_verified','release':args.release}));return 0
    except (OSError,ValueError,KeyError,TypeError,HTTPError,URLError) as exc:
        # Never print response body or credential-bearing request details.
        print('Preview deployment/verification failed: '+type(exc).__name__,file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
