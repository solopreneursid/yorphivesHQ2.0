"""Pre-registered, record-only experiments; no external execution or investment authority."""
import json
from .core import DomainError, required
from .strategy import Strategy
from .security import Reviewers
from .flow import bounded_int

MAX_EXPERIMENTS=64

def current_review(store, eid):
    row=store.db.execute("SELECT event_id,actor,payload FROM events WHERE kind='review' AND json_extract(payload,'$.evidence_id')=? ORDER BY seq DESC LIMIT 1",(eid,)).fetchone()
    if row:
        p=json.loads(row['payload'])
        if p['verdict']=='accepted' and p.get('assurance')=='authenticated_reviewer_attestation' and Reviewers(store)._state().get(row['actor'],{}).get('active'):
            return row['event_id']
    return None

class Lab:
    def __init__(self,store): self.store=store
    def _state(self):
        plans, outcomes={},{}
        for r in self.store.db.execute("SELECT event_id,kind,payload FROM events WHERE kind IN ('lab_plan','lab_result') ORDER BY seq"):
            p=json.loads(r['payload'])
            if r['kind']=='lab_plan': plans[r['event_id']]=p
            else: outcomes[p['experiment_id']]=p
        return plans,outcomes
    def plan(self, opportunity_id, hypothesis, metric, unit, direction, threshold, protocol):
        if direction not in ('at_least','at_most'): raise DomainError('invalid threshold direction')
        bounded_int(threshold,'threshold',-10**12,10**12)
        p={k:required(v,k,4000) for k,v in {'hypothesis':hypothesis,'metric':metric,'unit':unit,'protocol':protocol}.items()}
        with self.store.transaction():
            self.store.verify(); plans,_=self._state(); opportunities=Strategy(self.store)._state()[0]
            if opportunity_id not in opportunities or any(v['supersedes']==opportunity_id for v in opportunities.values()): raise DomainError('unknown or superseded opportunity')
            if len(plans)>=MAX_EXPERIMENTS: raise DomainError('experiment inventory full')
            return self.store.append('lab_plan','local-os-owner',{**p,'opportunity_id':opportunity_id,'direction':direction,'threshold':threshold,'authorization':'none'})
    def result(self, experiment_id, observed, evidence_id, limitations):
        bounded_int(observed,'observed value',-10**12,10**12)
        limitations=required(limitations,'limitations',4000)
        with self.store.transaction():
            self.store.verify(); plans,outcomes=self._state()
            if experiment_id not in plans or experiment_id in outcomes: raise DomainError('unknown or already recorded experiment')
            if evidence_id not in self.store.state()[0]: raise DomainError('unknown result evidence')
            seqs={r['event_id']:r['seq'] for r in self.store.db.execute('SELECT event_id,seq FROM events WHERE event_id IN (?,?)',(experiment_id,evidence_id))}
            if seqs[evidence_id]<=seqs[experiment_id]: raise DomainError('result evidence must be recorded after experiment registration')
            review_id=current_review(self.store,evidence_id)
            if not review_id: raise DomainError('authenticated accepted result evidence required')
            p=plans[experiment_id]; met=observed>=p['threshold'] if p['direction']=='at_least' else observed<=p['threshold']
            return self.store.append('lab_result','local-os-owner',{'experiment_id':experiment_id,'observed':observed,'evidence_id':evidence_id,'review_id':review_id,'threshold_met':met,'limitations':limitations,'measurement_independently_verified':False})
    def list(self):
        with self.store.transaction():
            self.store.verify(); plans,outcomes=self._state(); opportunities=Strategy(self.store)._state()[0]
            superseded={v['supersedes'] for v in opportunities.values() if v['supersedes']}
            rows=[]
            for eid,p in plans.items():
                r=outcomes.get(eid)
                state='awaiting_result' if not r else 'threshold_met' if r['threshold_met'] else 'threshold_not_met'
                if p['opportunity_id'] in superseded or (r and current_review(self.store,r['evidence_id'])!=r['review_id']): state='reassessment_required'
                rows.append({'experiment_id':eid,**p,'result':r,'state':state})
            return rows
