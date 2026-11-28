"""Evidence-linked strategic hypotheses. Readiness is not investment approval."""
import json
from .core import DomainError, required
from .security import Reviewers, _matches

DIMENSIONS = ('demand', 'competition', 'economics', 'feasibility', 'risk')
MAX_OPPORTUNITIES = 64
MAX_REFS = 8

class Strategy:
    def __init__(self, store):
        self.store = store

    def _state(self):
        opportunities, critiques, latest = {}, {}, {}
        for row in self.store.db.execute("SELECT event_id,kind,actor,payload FROM events WHERE kind IN ('strategy_opportunity','strategy_critique','review') ORDER BY seq"):
            p = json.loads(row['payload'])
            if row['kind'] == 'strategy_opportunity':
                opportunities[row['event_id']] = p
            elif row['kind'] == 'strategy_critique':
                critiques[p['opportunity_id']] = {**p, 'reviewer_id': row['actor']}
            else:
                latest[p['evidence_id']] = (row['event_id'], p, row['actor'])
        return opportunities, critiques, latest

    def _snapshot(self, opportunity, critique, latest, reviewers):
        gaps = []
        for dimension, refs in opportunity['dimensions'].items():
            if not refs:
                gaps.append(dimension + ': missing evidence')
            for eid, review_id in refs.items():
                current = latest.get(eid)
                if not current or current[0] != review_id or current[1]['verdict'] != 'accepted' or current[1].get('assurance') != 'authenticated_reviewer_attestation' or not reviewers.get(current[2], {}).get('active'):
                    gaps.append(dimension + ': evidence requires new authenticated review and proposal revision')
        # A reused source cannot alone establish corroboration; no automated
        # assertion of evidence independence, accuracy or market demand.
        if not critique:
            state = 'research_required' if gaps else 'critical_review_required'
        elif critique['verdict'] == 'reject':
            state = 'rejected'
        elif not reviewers.get(critique['reviewer_id'], {}).get('active'):
            state = 'critical_review_required'
        elif gaps:
            state = 'reassessment_required'
        elif critique['verdict'] == 'revise':
            state = 'revision_required'
        else:
            state = 'founder_review_candidate'
        return {'state': state, 'gaps': gaps, 'critique': critique,
                'authorization': 'none', 'independence_verified': False}

    def propose(self, *, title, customer, problem, approach, counterargument, validation, dimensions, supersedes=None):
        if not isinstance(dimensions, dict) or set(dimensions) != set(DIMENSIONS):
            raise DomainError('provide exactly five strategic evidence dimensions')
        for refs in dimensions.values():
            if not isinstance(refs, list) or len(refs) > MAX_REFS or any(not isinstance(e, str) or len(e) > 128 for e in refs) or len(refs) != len(set(refs)):
                raise DomainError('each dimension requires zero to eight distinct evidence IDs')
        payload = {k: required(v, k, 256 if k == 'title' else 4000) for k,v in {
            'title':title, 'customer':customer, 'problem':problem, 'approach':approach,
            'counterargument':counterargument, 'validation':validation}.items()}
        with self.store.transaction():
            self.store.verify()
            opportunities, _, latest = self._state()
            if len(opportunities) >= MAX_OPPORTUNITIES:
                raise DomainError('opportunity inventory full; archival required')
            if supersedes is not None and (supersedes not in opportunities or any(p['supersedes'] == supersedes for p in opportunities.values())):
                raise DomainError('unknown or already superseded opportunity')
            evidence = self.store.state()[0]
            pinned = {}
            for dim, refs in dimensions.items():
                pinned[dim] = {}
                for eid in refs:
                    if eid not in evidence:
                        raise DomainError('unknown evidence ID')
                    pinned[dim][eid] = latest[eid][0] if eid in latest else None
            return self.store.append('strategy_opportunity', 'local-os-owner', {**payload, 'dimensions':pinned,
                'supersedes':supersedes, 'authorization':'none'})

    def critique(self, reviewer_id, credential, opportunity_id, verdict, rationale):
        rationale = required(rationale, 'rationale', 4000)
        if verdict not in ('advance', 'revise', 'reject'):
            raise DomainError('invalid strategic review verdict')
        with self.store.transaction():
            self.store.verify()
            reviewer = Reviewers(self.store)._state().get(reviewer_id)
            if not reviewer or not reviewer['active'] or not _matches(reviewer, credential):
                raise DomainError('invalid reviewer credential')
            opportunities, critiques, latest = self._state()
            if opportunity_id not in opportunities:
                raise DomainError('unknown opportunity')
            if any(p['supersedes'] == opportunity_id for p in opportunities.values()):
                raise DomainError('opportunity superseded')
            # At most 24 strategic reviews per reviewer per rolling day.
            from datetime import datetime
            from .flow import now_seconds
            recent = self.store.db.execute("SELECT ts FROM events WHERE kind='strategy_critique' AND actor=? ORDER BY seq DESC LIMIT 24", (reviewer_id,))
            if sum(datetime.fromisoformat(row['ts']).timestamp() > now_seconds()-86400 for row in recent) >= 24:
                raise DomainError('strategic reviewer quota exhausted')
            evidence_reviewers = {latest[eid][2] for refs in opportunities[opportunity_id]['dimensions'].values() for eid in refs if eid in latest}
            if reviewer_id in evidence_reviewers:
                raise DomainError('strategic critic must differ from evidence reviewers')
            if verdict == 'advance' and self._snapshot(opportunities[opportunity_id], None, latest, Reviewers(self.store)._state())['gaps']:
                raise DomainError('cannot advance with evidence gaps')
            return self.store.append('strategy_critique', reviewer_id, {'opportunity_id':opportunity_id,'verdict':verdict,'rationale':rationale,'independence_verified':False})

    def list(self):
        with self.store.transaction():
            self.store.verify()
            opportunities, critiques, latest = self._state()
            reviewers = Reviewers(self.store)._state()
            superseded = {p['supersedes'] for p in opportunities.values() if p['supersedes']}
            result = []
            for oid, p in opportunities.items():
                record = {'opportunity_id':oid, **p, **self._snapshot(p, critiques.get(oid), latest, reviewers)}
                if oid in superseded: record['state'] = 'superseded'
                result.append(record)
            return result
