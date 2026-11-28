"""Claim-level reviewer attestations and conservative source-diversity checks.
Different hosts are not proof of independent publication or factual accuracy.
"""
import json
from urllib.parse import urlsplit
from .core import DomainError, required
from .security import Reviewers, _matches
from .lab import current_review
from .research import Research

MAX_CLAIMS=64
MAX_ATTESTATIONS=8

class Corroboration:
    def __init__(self,store): self.store=store
    def _state(self):
        claims, assessments={},{}
        for row in self.store.db.execute("SELECT event_id,kind,payload FROM events WHERE kind IN ('claim_registered','claim_attested') ORDER BY seq"):
            p=json.loads(row['payload'])
            if row['kind']=='claim_registered': claims[row['event_id']]=p
            else: assessments.setdefault(p['claim_id'],{})[p['evidence_id']]=p
        return claims,assessments
    def register(self,statement):
        statement=required(statement,'claim',2048)
        with self.store.transaction():
            self.store.verify(); claims,_=self._state()
            if len(claims)>=MAX_CLAIMS or any(c['statement'].casefold()==statement.casefold() for c in claims.values()): raise DomainError('claim inventory full or duplicate claim')
            return self.store.append('claim_registered','local-os-owner',{'statement':statement})
    def attest(self,cid,eid,reviewer_id,token,stance,publisher,rationale):
        if stance not in ('supports','contradicts','unclear'): raise DomainError('invalid stance')
        publisher=required(publisher,'publisher identity',256).casefold(); rationale=required(rationale,'rationale',4000)
        with self.store.transaction():
            self.store.verify(); claims,assessments=self._state(); reviewer=Reviewers(self.store)._state().get(reviewer_id)
            if not reviewer or not reviewer['active'] or not _matches(reviewer,token): raise DomainError('invalid reviewer credential')
            e=self.store.state()[0].get(eid)
            if cid not in claims or not e or e.get('origin')!='public_https_excerpt': raise DomainError('registered claim and public collection evidence required')
            if not Research(self.store)._state()[0].get(e.get('source_id'),{}).get('enabled'): raise DomainError('source disabled')
            review=current_review(self.store,eid)
            if not review: raise DomainError('current accepted authenticated evidence required')
            prior=assessments.get(cid,{})
            if eid not in prior and len(prior)>=MAX_ATTESTATIONS: raise DomainError('claim quota exhausted')
            if eid in prior and prior[eid]['review_id']==review and Reviewers(self.store)._state().get(prior[eid]['reviewer_id'],{}).get('active'): raise DomainError('current attestation already exists')
            count=self.store.db.execute("SELECT count(*) FROM events WHERE kind='claim_attested' AND json_extract(payload,'$.claim_id')=?",(cid,)).fetchone()[0]
            if count>=32: raise DomainError('claim revision quota exhausted')
            host=urlsplit(e['source']).hostname
            if not host: raise DomainError('source host missing')
            return self.store.append('claim_attested',reviewer_id,{'claim_id':cid,'evidence_id':eid,'review_id':review,'reviewer_id':reviewer_id,'stance':stance,'publisher_label':publisher,'host':host,'body_sha256':e['body_sha256'],'rationale':rationale,'publisher_independence_verified':False})
    def list(self):
        with self.store.transaction():
            self.store.verify(); claims,assessments=self._state(); reviewers=Reviewers(self.store)._state(); sources=Research(self.store)._state()[0]; evidence=self.store.state()[0]; out=[]
            for cid,c in claims.items():
                rows=[]; supports=[]; conflicts=0; stale=0
                for eid,a in assessments.get(cid,{}).items():
                    valid=bool(reviewers.get(a['reviewer_id'],{}).get('active') and current_review(self.store,eid)==a['review_id'] and sources.get(evidence[eid].get('source_id'),{}).get('enabled'))
                    rows.append({**a,'current':valid})
                    if not valid: stale+=1
                    elif a['stance']=='contradicts': conflicts+=1
                    elif a['stance']=='supports': supports.append(a)
                distinct=any(all(a[k]!=b[k] for k in ('publisher_label','host','body_sha256','reviewer_id')) for i,a in enumerate(supports) for b in supports[i+1:])
                state='contradictory_attestations' if conflicts else 'reassessment_required' if stale else 'multiple_source_support_attested' if distinct else 'insufficient_corroboration'
                out.append({'claim_id':cid,**c,'state':state,'attestations':rows,'independent_corroboration_verified':False,'semantic_verification':False,'authorization':'none'})
            return out
