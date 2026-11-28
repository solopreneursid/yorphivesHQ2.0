"""Read-only, exact-reference reconciliation of reviewed INR cash records.
A supplied statement is not an independent bank connection or proof of completeness.
"""
import argparse
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from .core import Store, DomainError, canonical, required
from .security import Reviewers, owner_gate, private_database

MAX_BYTES = 9500
MAX_ROWS = 64


def _day(value):
    try:
        if not isinstance(value,str) or date.fromisoformat(value).isoformat()!=value or date.fromisoformat(value)>date.today(): raise ValueError()
    except ValueError as exc: raise DomainError('nonfuture ISO date required') from exc
    return value


def validate(statement):
    if not isinstance(statement,dict) or set(statement)!={'start','end','currency','rows'} or statement['currency']!='INR': raise DomainError('invalid INR statement schema')
    start,end=_day(statement['start']),_day(statement['end'])
    if start>end: raise DomainError('invalid statement interval')
    if not isinstance(statement['rows'],list) or len(statement['rows'])>MAX_ROWS: raise DomainError('invalid statement row count')
    rows={}
    for r in statement['rows']:
        if not isinstance(r,dict) or set(r)!={'reference','day','direction','paise'}: raise DomainError('invalid statement row')
        ref=required(r['reference'],'reference',128).casefold(); day=_day(r['day'])
        if ref in rows or not start<=day<=end or r['direction'] not in ('inflow','outflow') or type(r['paise']) is not int or not 1<=r['paise']<=10**12: raise DomainError('duplicate or invalid statement row')
        rows[ref]=(day,r['direction'],r['paise'])
    if len(canonical(statement).encode())>MAX_BYTES: raise DomainError('statement exceeds evidence size budget')
    return rows


def _current_review(store,eid,reviewers):
    row=store.db.execute("SELECT event_id,actor,payload FROM events WHERE kind='review' AND json_extract(payload,'$.evidence_id')=? ORDER BY seq DESC LIMIT 1",(eid,)).fetchone()
    if row:
        p=json.loads(row['payload'])
        if p['verdict']=='accepted' and p.get('assurance')=='authenticated_reviewer_attestation' and reviewers.get(row['actor'],{}).get('active'): return row['event_id']
    return None


def reconcile(store, statement, evidence_id):
    rows=validate(statement); serialized=canonical(statement); fingerprint=sha256(serialized.encode()).hexdigest()
    with store.transaction():
        head=store.verify(); reviewers=Reviewers(store)._state()
        e=store.db.execute("SELECT payload FROM events WHERE kind='evidence' AND event_id=?",(evidence_id,)).fetchone()
        p=json.loads(e['payload']) if e else {}
        if p.get('source')!='bank-statement:'+fingerprint or p.get('observation')!=serialized or not _current_review(store,evidence_id,reviewers): raise DomainError('current authenticated review of exact statement evidence required')
        ledger={}; stale=[]
        for r in store.db.execute("SELECT event_id,payload FROM events WHERE kind='cash_entry' ORDER BY seq"):
            p=json.loads(r['payload'])
            if not statement['start']<=p['day']<=statement['end']: continue
            ref=p['reference'].casefold()
            if ref in ledger: raise DomainError('duplicate ledger reference')
            ledger[ref]=(p['day'],p['direction'],p['paise'])
            if _current_review(store,p['evidence_id'],reviewers)!=p['review_id']: stale.append(ref)
        matched=sorted(k for k in ledger.keys() & rows.keys() if ledger[k]==rows[k]); mismatch=sorted((ledger.keys() & rows.keys())-set(matched)); missing=sorted(ledger.keys()-rows.keys()); unknown=sorted(rows.keys()-ledger.keys())
        complete=not (stale or mismatch or missing or unknown)
        return {'state':'supplied_statement_matches' if complete else 'reassessment_required','statement_sha256':fingerprint,'journal_head':head['head_hash'],'matched_count':len(matched),'mismatched_references':mismatch,'missing_from_statement':missing,'missing_from_ledger':unknown,'stale_ledger_references':sorted(stale),'bank_independently_verified':False,'statement_completeness_verified':False,'authorization':'none'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--db',required=True); parser.add_argument('statement'); parser.add_argument('evidence_id'); a=parser.parse_args(argv)
    try:
        with Path(a.statement).open('rb') as f: raw=f.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES: raise DomainError('statement too large')
        def unique(pairs):
            result={}
            for k,v in pairs:
                if k in result: raise DomainError('duplicate JSON key')
                result[k]=v
            return result
        statement=json.loads(raw,object_pairs_hook=unique)
        private_database(a.db)
        with Store(a.db) as store:
            owner_gate(store,'reconcile'); report=reconcile(store,statement,a.evidence_id)
        print(json.dumps(report,indent=2)); return 0 if report['state']=='supplied_statement_matches' else 2
    except (ValueError,OSError,sqlite3.Error,RecursionError) as exc:
        print('Reconciliation failed: '+type(exc).__name__,file=sys.stderr); return 1


if __name__=='__main__': raise SystemExit(main())
