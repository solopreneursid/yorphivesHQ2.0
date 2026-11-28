"""Opt-in bounded semantic research cycle. No factual or execution authority."""
import argparse
import json
import sqlite3
import sys
from .core import Store, DomainError, required
from .flow import now_seconds
from .security import owner_gate, private_database
from .intelligence import _profile, _qualified_id, learning_context
from .semantic import Semantic, MAX_DRAFTS

MAX_DAILY = 4
INTERVAL = 3600
SCAN = 32

def authorization(store):
    row=store.db.execute("SELECT event_id,payload FROM events WHERE kind='operation_policy' ORDER BY seq DESC LIMIT 1").fetchone()
    return {'id':row['event_id'],**json.loads(row['payload'])} if row else {'id':None,'enabled':False,'model_id':None}

def configure(store, enabled, model_id=None):
    if type(enabled) is not bool: raise DomainError('boolean authorization required')
    with store.transaction():
        store.verify()
        if enabled:
            model_id=required(model_id,'model ID',128)
            _qualified_id(store,model_id)
        else: model_id=None
        return store.append('operation_policy','local-os-owner',{'enabled':enabled,'model_id':model_id,'external_spend_paise':0})

def _select(store,cursor,model_id):
    rows=list(store.db.execute("SELECT seq,event_id FROM events WHERE kind='evidence' AND seq>? ORDER BY seq LIMIT ?",(cursor,SCAN)))
    if not rows and cursor:
        rows=list(store.db.execute("SELECT seq,event_id FROM events WHERE kind='evidence' ORDER BY seq LIMIT ?",(SCAN,)))
        cursor=0
    for row in rows:
        cursor=row['seq']
        try: p=_profile(store,row['event_id'])
        except DomainError: continue
        if not p['eligible_for_comparison'] or 'identical_body_elsewhere' in p['flags']: continue
        exists=store.db.execute("SELECT 1 FROM events WHERE kind='semantic_draft' AND json_extract(payload,'$.evidence_id')=? AND json_extract(payload,'$.review_id')=? AND json_extract(payload,'$.model_id')=? LIMIT 1",(p['evidence_id'],p['review_id'],model_id)).fetchone()
        if not exists: return cursor,p
    return cursor,None

def status(store):
    with store.transaction():
        store.verify()
        config=authorization(store)
        recent=store.db.execute("SELECT count(*) FROM events WHERE kind='operation_reserved' AND json_extract(payload,'$.at')>?",(now_seconds()-86400,)).fetchone()[0]
        row=store.db.execute("SELECT payload FROM events WHERE kind='operation_finished' ORDER BY seq DESC LIMIT 1").fetchone()
        return {'enabled':config['enabled'],'model_id':config['model_id'],'daily_reservations':recent,'daily_limit':MAX_DAILY,'last_result':json.loads(row['payload']) if row else None,'authorization':'none','external_spend_paise':0}

def tick(store):
    with store.transaction():
        store.verify()
        config=authorization(store)
        if not config['enabled']: return {'state':'disabled'}
        model_id=config['model_id']
        try: qualification=_qualified_id(store,model_id)
        except DomainError: return {'state':'qualification_required'}
        if store.db.execute("SELECT count(*) FROM events WHERE kind='semantic_draft'").fetchone()[0]>=MAX_DRAFTS: return {'state':'draft_capacity_reached'}
        now=now_seconds()
        previous=store.db.execute("SELECT event_id,payload FROM events WHERE kind='operation_reserved' ORDER BY seq DESC LIMIT 1").fetchone()
        last=json.loads(previous['payload']) if previous else None
        if last and now-last['at']<INTERVAL: return {'state':'interval_limited'}
        count=store.db.execute("SELECT count(*) FROM events WHERE kind='operation_reserved' AND json_extract(payload,'$.at')>?",(now-86400,)).fetchone()[0]
        if count>=MAX_DAILY: return {'state':'daily_budget_reached'}
        cursor,source=_select(store,last['cursor'] if last else 0,model_id)
        reservation=store.append('operation_reserved','yorpoperation',{'at':now,'cursor':cursor,'policy_id':config['id'],'qualification_id':qualification,'evidence_id':source['evidence_id'] if source else None})
    def guard():
        if authorization(store)!=config or _qualified_id(store,model_id)!=qualification:
            raise DomainError('operation authorization or qualification changed')
        current=_profile(store,source['evidence_id'])
        if current!=source or not current['eligible_for_comparison']:
            raise DomainError('operation evidence changed')
    result={'state':'no_eligible_evidence'}
    if source:
        try:
            draft=Semantic(store).generate(source['evidence_id'],model_id,guard=guard)
            result={'state':'draft_recorded','draft_id':draft['draft_id'],'created':draft['created']}
        except (DomainError,OSError,sqlite3.Error):
            result={'state':'blocked_or_failed'}
    with store.transaction():
        store.verify()
        store.append('operation_finished','yorpoperation',{'reservation_id':reservation,**result,'authorization':'none'})
    return result

def strategic_tasks(store, opportunity_id):
    """Read-only evidence of lessons for a specific active opportunity."""
    context=learning_context(store,opportunity_id)
    return {'opportunity_id':opportunity_id,'tasks':[{'kind':'review_previous_experiment','experiment_id':r['experiment_id'],'threshold_met':r['threshold_met'],'limitations':r['limitations'],'evidence_id':r['evidence_id'],'review_id':r['review_id']} for r in context['outcomes'] if r['prior_revision']], 'stale_outcomes':context['stale_outcomes'],'authorization':'none'}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',required=True)
    sub=parser.add_subparsers(dest='command',required=True)
    enable=sub.add_parser('enable');enable.add_argument('model_id')
    sub.add_parser('disable');sub.add_parser('status');sub.add_parser('tick')
    tasks=sub.add_parser('tasks');tasks.add_argument('opportunity_id')
    args=parser.parse_args(argv)
    try:
        private_database(args.db)
        with Store(args.db) as store:
            # Unattended tick uses private OS account plus persisted owner opt-in.
            if args.command!='tick': owner_gate(store,'operation-'+args.command)
            if args.command=='enable': result={'policy_id':configure(store,True,args.model_id)}
            elif args.command=='disable': result={'policy_id':configure(store,False)}
            elif args.command=='status': result=status(store)
            elif args.command=='tasks': result=strategic_tasks(store,args.opportunity_id)
            else: result=tick(store)
        print(json.dumps(result,indent=2));return 0
    except (ValueError,OSError,sqlite3.Error):
        print('Operation command failed; inspect local configuration.',file=sys.stderr);return 1

if __name__=='__main__': raise SystemExit(main())
