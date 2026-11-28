"""Compare supplied reconciled cash movements with a pinned projection month.
No profit or independently verified bank/market performance claim is made.
"""
import argparse
from calendar import monthrange
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from .core import Store, DomainError, canonical
from .security import owner_gate, private_database
from .intelligence import event, review_id, unique_json


def period(start, month):
    try:
        d=date.fromisoformat(start)
        if d.isoformat()!=start or d.day!=1 or type(month) is not int or not 1<=month<=36: raise ValueError()
        year, offset=divmod(d.year*12+d.month-1+month-1,12)
        return date(year,offset+1,1).isoformat(),date(year,offset+1,monthrange(year,offset+1)[1]).isoformat()
    except (ValueError,TypeError,OverflowError) as exc: raise DomainError('invalid projection start or month') from exc


def cash_variance(values,month,rows):
    # Projection assumes settlement in the same month; first month includes startup spend.
    expected_in=values['monthly_units']*values['price_paise']
    expected_out=values['monthly_units']*values['variable_cost_paise']+values['monthly_fixed_paise']+(values['startup_paise'] if month==1 else 0)
    actual_in=sum(r['paise'] for r in rows if r['direction']=='inflow')
    actual_out=sum(r['paise'] for r in rows if r['direction']=='outflow')
    return {'projected_inflow_paise':expected_in,'projected_outflow_paise':expected_out,'projected_net_movement_paise':expected_in-expected_out,'reported_inflow_paise':actual_in,'reported_outflow_paise':actual_out,'reported_net_movement_paise':actual_in-actual_out,'inflow_variance_paise':actual_in-expected_in,'outflow_variance_paise':actual_out-expected_out,'net_movement_variance_paise':actual_in-actual_out-expected_in+expected_out}


def compare(store,projection_id,scenario,first_month,month,statement,statement_evidence_id,scope_evidence_id):
    from .finance import Finance, CASES
    from .reconciliation import reconcile
    if scenario not in CASES: raise DomainError('unknown scenario')
    start,end=period(first_month,month)
    report=reconcile(store,statement,statement_evidence_id)
    if report['state']!='supplied_statement_matches' or (statement['start'],statement['end'])!=(start,end): raise DomainError('matching full calendar month statement required')
    scope={'projection_id':projection_id,'scenario':scenario,'first_month':first_month,'month':month,'statement_sha256':report['statement_sha256'],'assertion':'all statement movements attributed to this projection scope'}
    serialized=canonical(scope)
    with store.transaction():
        head=store.verify()
        if head['head_hash']!=report['journal_head']: raise DomainError('journal changed during reconciliation')
        p=event(store,'evidence',scope_evidence_id)
        if p['source']!='projection-scope:'+sha256(serialized.encode()).hexdigest() or p['observation']!=serialized or not review_id(store,scope_evidence_id): raise DomainError('reviewed exact scope attribution required')
        model=next((m for m in Finance(store)._list() if m['projection_id']==projection_id),None)
        if not model or model['state']!='evidence_linked_projection' or month>model['months']: raise DomainError('current evidence-linked projection required')
        created=store.db.execute("SELECT ts FROM events WHERE kind='finance_projection' AND event_id=?",(projection_id,)).fetchone()['ts']
        return {'projection_id':projection_id,'scenario':scenario,'month':month,'projection_recorded_before_period':created[:10]<start,'period_start':start,'period_end':end,'scope_evidence_id':scope_evidence_id,'statement_sha256':report['statement_sha256'],'journal_head':head['head_hash'],**cash_variance(model['scenarios'][scenario]['values'],month,statement['rows']),'bank_independently_verified':False,'scope_independently_verified':False,'is_profit':False,'authorization':'none'}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--db',required=True);p.add_argument('projection_id');p.add_argument('scenario');p.add_argument('first_month');p.add_argument('month',type=int);p.add_argument('statement');p.add_argument('statement_evidence_id');p.add_argument('scope_evidence_id');a=p.parse_args(argv)
    try:
        with Path(a.statement).open('rb') as f: raw=f.read(9501)
        if len(raw)>9500: raise DomainError('statement too large')
        statement=unique_json(raw);private_database(a.db)
        with Store(a.db) as store:
            owner_gate(store,'variance');report=compare(store,a.projection_id,a.scenario,a.first_month,a.month,statement,a.statement_evidence_id,a.scope_evidence_id)
        print(json.dumps(report,indent=2));return 0
    except (ValueError,OSError,sqlite3.Error) as exc:
        print('Variance comparison failed: '+type(exc).__name__,file=sys.stderr);return 1

if __name__=='__main__': raise SystemExit(main())
