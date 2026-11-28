"""Evidence-linked INR cash ledger. Not bank reconciliation or statutory accounts."""
from datetime import date
import json
from .core import DomainError, required
from .flow import bounded_int
from .lab import current_review

MAX_ENTRIES=512

class Accounting:
    def __init__(self,store):self.store=store
    def _state(self):
        return {r['event_id']:json.loads(r['payload']) for r in self.store.db.execute("SELECT event_id,payload FROM events WHERE kind='cash_entry' ORDER BY seq")}
    def record(self,reference,day,direction,paise,evidence_id,description,reverses=None):
        reference=required(reference,'transaction reference',128);description=required(description,'description',2048)
        try:
            if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day or date.fromisoformat(day)>date.today(): raise ValueError()
        except ValueError as exc: raise DomainError('cash date must be a nonfuture ISO date') from exc
        if direction not in ('inflow','outflow'): raise DomainError('invalid cash direction')
        bounded_int(paise,'cash amount',1,10**12)
        with self.store.transaction():
            self.store.verify(); entries=self._state()
            if len(entries)>=MAX_ENTRIES or any(r['reference'].casefold()==reference.casefold() or r['evidence_id']==evidence_id for r in entries.values()):raise DomainError('entry limit, duplicate reference or reused evidence')
            if reverses is not None:
                original=entries.get(reverses)
                if not original or original['reverses'] or any(r['reverses']==reverses for r in entries.values()) or original['paise']!=paise or original['direction']==direction or day<original['day']:raise DomainError('invalid full reversal')
            e=self.store.state()[0].get(evidence_id);review=current_review(self.store,evidence_id)
            if not e or not review or e['source']!=f'cash:{reference}':raise DomainError('accepted authenticated evidence bound to cash reference required')
            return self.store.append('cash_entry','local-os-owner',{'reference':reference,'day':day,'direction':direction,'paise':paise,'evidence_id':evidence_id,'review_id':review,'description':description,'reverses':reverses,'authorization':'none'})
    def list(self):
        with self.store.transaction():
            self.store.verify(); rows=[];reported=reviewed=0
            for eid,p in self._state().items():
                current=current_review(self.store,p['evidence_id'])==p['review_id']; signed=p['paise'] if p['direction']=='inflow' else -p['paise']
                reported+=signed
                if current: reviewed+=signed
                rows.append({'entry_id':eid,**p,'state':'reviewed_record' if current else 'reassessment_required'})
            return {'entries':rows,'reported_net_cash_paise':reported,'currently_reviewed_net_cash_paise':reviewed,'all_entries_current':all(r['state']=='reviewed_record' for r in rows),'bank_reconciled':False,'is_profit':False,'authorization':'none'}
