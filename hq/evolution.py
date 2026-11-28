"""Record-only update qualification: no candidate execution or release authority."""
import hashlib
import json
import os
import stat
from pathlib import Path
from .core import DomainError, required
from .security import Reviewers, _matches
from .flow import bounded_int
from .lab import current_review

CHECKS = ('provenance', 'licensing', 'isolation', 'security', 'functional', 'performance', 'recovery')
MAX_CANDIDATES = 32
MAX_ARTIFACT = 64 * 1024 * 1024


def fingerprint(path):
    """Hash an owner-supplied regular file, not executable instructions."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(Path(path), flags)
    with os.fdopen(fd, 'rb') as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MAX_ARTIFACT:
            raise DomainError('candidate must be a nonempty regular file of at most 64 MiB')
        h = hashlib.sha256(); size = 0
        for block in iter(lambda: f.read(1024 * 1024), b''):
            size += len(block)
            if size > MAX_ARTIFACT: raise DomainError('artifact size limit exceeded')
            h.update(block)
        after = os.fstat(f.fileno())
        if (size, before.st_mtime_ns, before.st_ctime_ns) != (before.st_size, after.st_mtime_ns, after.st_ctime_ns) or after.st_size != size:
            raise DomainError('artifact changed while hashing')
        return {'sha256': h.hexdigest(), 'bytes': size}


class Evolution:
    def __init__(self, store): self.store = store

    def _state(self):
        candidates, reports, reviews, decisions, followups = {}, {}, {}, {}, {}
        for row in self.store.db.execute("SELECT event_id,kind,payload FROM events WHERE kind IN ('update_candidate','update_report','update_critique','update_decision','update_followup') ORDER BY seq"):
            p = json.loads(row['payload']); kind = row['kind']; eid = row['event_id']
            if kind == 'update_candidate': candidates[eid] = p
            elif kind == 'update_report': reports[p['candidate_id']] = {**p,'report_id':eid}
            elif kind == 'update_critique': reviews[p['candidate_id']] = {**p,'critique_id':eid}
            elif kind == 'update_decision': decisions[p['candidate_id']] = {**p,'decision_id':eid}
            else: followups[p['candidate_id']] = p
        return candidates, reports, reviews, decisions, followups

    def propose(self, component, rationale, license_name, origin, baseline, candidate):
        p = {k:required(v,k,2048) for k,v in dict(component=component,rationale=rationale,license=license_name,origin=origin).items()}
        base, new = fingerprint(baseline), fingerprint(candidate)
        if base == new: raise DomainError('candidate identical to baseline')
        with self.store.transaction():
            self.store.verify(); candidates,*_ = self._state()
            if len(candidates) >= MAX_CANDIDATES: raise DomainError('candidate inventory full')
            if any(x['component']==p['component'] and x['candidate']==new for x in candidates.values()): raise DomainError('duplicate candidate')
            return self.store.append('update_candidate','local-os-owner',{**p,'baseline':base,'candidate':new,'authorization':'none'})

    def _gaps(self, report):
        if not report: return ['validation report required']
        gaps = [f'{k}: accepted pinned review required' for k,ref in report['checks'].items() if current_review(self.store,ref['evidence_id'])!=ref['review_id']]
        if report['candidate_cpu_ms'] > report['baseline_cpu_ms']: gaps.append('CPU regression')
        if report['candidate_peak_kib'] > report['baseline_peak_kib']: gaps.append('memory regression')
        return gaps

    def report(self, cid, baseline, candidate, checks, baseline_cpu_ms, candidate_cpu_ms, baseline_peak_kib, candidate_peak_kib):
        if not isinstance(checks,dict) or set(checks)!=set(CHECKS) or any(not isinstance(v,str) for v in checks.values()) or len(set(checks.values()))!=len(CHECKS):
            raise DomainError('one distinct evidence ID per validation check required')
        metrics = dict(baseline_cpu_ms=baseline_cpu_ms,candidate_cpu_ms=candidate_cpu_ms,baseline_peak_kib=baseline_peak_kib,candidate_peak_kib=candidate_peak_kib)
        for k,v in metrics.items(): bounded_int(v,k,1,10**12)
        base,new=fingerprint(baseline),fingerprint(candidate)
        with self.store.transaction():
            self.store.verify(); candidates,reports,_,decisions,_=self._state()
            p=candidates.get(cid)
            if not p or cid in decisions or base!=p['baseline'] or new!=p['candidate']: raise DomainError('unknown, closed or changed candidate/baseline')
            if cid in reports and not self._gaps(reports[cid]): raise DomainError('current validation report already exists')
            count=self.store.db.execute("SELECT count(*) FROM events WHERE kind='update_report' AND json_extract(payload,'$.candidate_id')=?",(cid,)).fetchone()[0]
            if count>=4: raise DomainError('report revision quota exhausted')
            seq=self.store.db.execute('SELECT seq FROM events WHERE event_id=?',(cid,)).fetchone()['seq']
            refs={}
            for key,eid in checks.items():
                r=self.store.db.execute("SELECT seq,payload FROM events WHERE kind='evidence' AND event_id=?",(eid,)).fetchone()
                # Each attestation explicitly identifies the exact candidate and check.
                if not r or r['seq']<=seq or json.loads(r['payload'])['source']!=f"update:{new['sha256']}:{key}": raise DomainError('validation evidence must postdate registration and identify candidate digest and check')
                review=current_review(self.store,eid)
                if not review: raise DomainError('authenticated accepted evidence required')
                refs[key]={'evidence_id':eid,'review_id':review}
            return self.store.append('update_report','local-os-owner',{'candidate_id':cid,'checks':refs,**metrics,'measurement_assurance':'operator_reported_not_independently_verified','authorization':'none'})

    def critique(self, cid, reviewer_id, token, verdict, rationale):
        if verdict not in ('advance','reject'): raise DomainError('invalid critique')
        rationale=required(rationale,'rationale',4000)
        with self.store.transaction():
            self.store.verify(); candidates,reports,_,decisions,_=self._state()
            reviewer=Reviewers(self.store)._state().get(reviewer_id)
            if not reviewer or not reviewer['active'] or not _matches(reviewer,token): raise DomainError('invalid reviewer credential')
            report=reports.get(cid)
            if cid not in candidates or cid in decisions or not report: raise DomainError('candidate has no open validation report')
            for ref in report['checks'].values():
                row=self.store.db.execute('SELECT actor FROM events WHERE event_id=?',(ref['review_id'],)).fetchone()
                if row and row['actor']==reviewer_id: raise DomainError('critic must differ from evidence reviewers')
            if verdict=='advance' and self._gaps(report): raise DomainError('validation gaps or resource regression')
            return self.store.append('update_critique',reviewer_id,{'candidate_id':cid,'report_id':report['report_id'],'reviewer_id':reviewer_id,'verdict':verdict,'rationale':rationale,'independence_verified':False})

    def _ready(self, report, critique):
        return bool(report and critique and critique['report_id']==report['report_id'] and critique['verdict']=='advance' and Reviewers(self.store)._state().get(critique['reviewer_id'],{}).get('active') and not self._gaps(report))

    def decide(self,cid,baseline,candidate,verdict,rationale):
        if verdict not in ('recommend_manual_release','reject'): raise DomainError('invalid owner decision')
        rationale=required(rationale,'rationale',4000)
        base,new=fingerprint(baseline),fingerprint(candidate)
        with self.store.transaction():
            self.store.verify(); candidates,reports,critiques,decisions,_=self._state()
            p=candidates.get(cid)
            if not p or cid in decisions or p['baseline']!=base or p['candidate']!=new: raise DomainError('unknown, closed or changed candidate/baseline')
            if verdict=='recommend_manual_release' and not self._ready(reports.get(cid),critiques.get(cid)): raise DomainError('fresh validation and separate critique required')
            return self.store.append('update_decision','local-os-owner',{'candidate_id':cid,'verdict':verdict,'rationale':rationale,'authorization':'none','executed':False})

    def followup(self,cid,outcome,evidence_id,lesson):
        if outcome not in ('observed_success','observed_regression','observed_rollback'): raise DomainError('invalid observed outcome')
        lesson=required(lesson,'lesson',4000)
        with self.store.transaction():
            self.store.verify(); candidates,_,_,decisions,followups=self._state()
            d=decisions.get(cid); p=candidates.get(cid)
            if not d or d['verdict']!='recommend_manual_release' or cid in followups: raise DomainError('no open manual-release recommendation')
            row=self.store.db.execute("SELECT seq,payload FROM events WHERE kind='evidence' AND event_id=?",(evidence_id,)).fetchone()
            decision_seq=self.store.db.execute('SELECT seq FROM events WHERE event_id=?',(d['decision_id'],)).fetchone()['seq']
            if not row or row['seq']<=decision_seq or json.loads(row['payload'])['source']!=f"update:{p['candidate']['sha256']}:outcome": raise DomainError('fresh candidate-bound outcome evidence required')
            review=current_review(self.store,evidence_id)
            if not review: raise DomainError('accepted authenticated outcome evidence required')
            return self.store.append('update_followup','local-os-owner',{'candidate_id':cid,'outcome':outcome,'evidence_id':evidence_id,'review_id':review,'lesson':lesson,'rollback_recommended':outcome=='observed_regression','authorization':'none','executed':False})

    def list(self):
        with self.store.transaction():
            self.store.verify(); candidates,reports,critiques,decisions,followups=self._state(); rows=[]
            for cid,p in candidates.items():
                r,c,d,f=reports.get(cid),critiques.get(cid),decisions.get(cid),followups.get(cid)
                gaps=self._gaps(r); ready=self._ready(r,c)
                state='validation_required' if not r else 'founder_review_candidate' if ready else 'validation_or_critique_required'
                if d: state='rejected' if d['verdict']=='reject' else 'manual_release_recommended' if ready else 'reassessment_required'
                if f and current_review(self.store,f['evidence_id'])!=f['review_id']: state='reassessment_required'
                rows.append({'candidate_id':cid,**p,'state':state,'gaps':gaps,'report':r,'critique':c,'decision':d,'followup':f})
            return rows
