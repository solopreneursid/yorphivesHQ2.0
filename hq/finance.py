"""Bounded, evidence-linked financial projections; never an execution authority."""
import json
from .core import DomainError, required, POLICY
from .strategy import Strategy
from .security import Reviewers

CASES = ('downside', 'base', 'upside')
FIELDS = ('monthly_units', 'price_paise', 'variable_cost_paise', 'monthly_fixed_paise', 'startup_paise', 'opening_cash_paise')
MAX_MODELS = 128
MAX_VALUE = 10**12
MAX_UNITS = 10**7


def project(values, months):
    """Constant monthly volumes, same-month settlement, all amounts in INR paise."""
    if type(months) is not int or not 1 <= months <= 36:
        raise DomainError('projection horizon must be 1–36 months')
    if not isinstance(values, dict) or set(values) != set(FIELDS):
        raise DomainError('exactly six financial assumptions required')
    for key, val in values.items():
        if type(val) is not int or not 0 <= val <= (MAX_UNITS if key == 'monthly_units' else MAX_VALUE):
            raise DomainError('invalid nonnegative integer assumption: ' + key)
    units, price, variable, fixed, startup, opening = (values[k] for k in FIELDS)
    contribution = price - variable
    revenue = units * price
    operating = units * contribution - fixed
    cash = opening - startup
    first_shortfall = 0 if cash < 0 else None
    recovery = 0 if startup == 0 else None
    timeline = []
    for month in range(1, months + 1):
        cash += operating
        if cash < 0 and first_shortfall is None:
            first_shortfall = month
        if recovery is None and month * operating >= startup:
            recovery = month
        timeline.append({'month':month, 'revenue_paise':revenue, 'operating_result_paise':operating, 'closing_cash_paise':cash})
    return {'monthly_revenue_paise': revenue, 'monthly_contribution_paise': units*contribution,
            'unit_contribution_paise':contribution, 'monthly_operating_result_paise':operating,
            'break_even_units': (fixed+contribution-1)//contribution if contribution>0 else (0 if fixed==0 else None),
            'horizon_net_result_paise':months*operating-startup, 'first_cash_shortfall_month':first_shortfall,
            'startup_payback_month':recovery, 'peak_funding_gap_paise':max(0, startup-opening, -cash),
            'closing_cash_paise':cash, 'timeline':timeline}


class Finance:
    def __init__(self, store): self.store = store

    def _models(self):
        return {row['event_id']:json.loads(row['payload']) for row in self.store.db.execute("SELECT event_id,payload FROM events WHERE kind='finance_projection' ORDER BY seq")}

    def create(self, opportunity_id, title, months, scenarios, supersedes=None):
        title = required(title, 'title', 256)
        if not isinstance(scenarios, dict) or set(scenarios) != set(CASES):
            raise DomainError('provide downside, base and upside scenarios')
        clean = {}
        for case in CASES:
            scenario = scenarios[case]
            if not isinstance(scenario, dict) or set(scenario) != {'values','evidence','rationale'}:
                raise DomainError('each scenario requires values, evidence and rationale')
            values, refs = scenario['values'], scenario['evidence']
            project(values, months)
            if not isinstance(refs, dict) or set(refs) != set(FIELDS):
                raise DomainError('evidence map must cover all six assumptions; use empty lists for unknowns')
            for ids in refs.values():
                if not isinstance(ids,list) or len(ids)>4 or any(not isinstance(e,str) or not e or len(e)>128 for e in ids) or len(set(ids))!=len(ids):
                    raise DomainError('each assumption supports zero to four distinct evidence IDs')
            clean[case] = {'values':dict(values),'evidence':refs,'rationale':required(scenario['rationale'],'rationale',4000)}
        # Require scenario labels to reflect projected economics, not arbitrary optimism.
        results = [project(clean[c]['values'],months)['horizon_net_result_paise'] for c in CASES]
        if results != sorted(results): raise DomainError('scenario net results must be ordered downside <= base <= upside')
        with self.store.transaction():
            self.store.verify()
            models=self._models()
            if len(models)>=MAX_MODELS: raise DomainError('projection inventory full; archival required')
            opportunities, _, latest = Strategy(self.store)._state()
            if not isinstance(opportunity_id,str) or opportunity_id not in opportunities or any(p['supersedes']==opportunity_id for p in opportunities.values()):
                raise DomainError('unknown or superseded opportunity')
            if supersedes is not None and (not isinstance(supersedes,str) or supersedes not in models or models[supersedes]['opportunity_id']!=opportunity_id or any(p['supersedes']==supersedes for p in models.values())):
                raise DomainError('unknown, unrelated or superseded projection')
            evidence=self.store.state()[0]
            for case in CASES:
                pinned={}
                for field, ids in clean[case]['evidence'].items():
                    if any(e not in evidence for e in ids): raise DomainError('unknown financial evidence ID')
                    pinned[field]={e:latest[e][0] if e in latest else None for e in ids}
                clean[case]['evidence']=pinned
            return self.store.append('finance_projection','local-os-owner',{'opportunity_id':opportunity_id,'title':title,'months':months,'scenarios':clean,'supersedes':supersedes,'method':'constant_volume_cash_v1','currency':'INR','authorization':'none'})

    def _list(self):
        models=self._models()
        strategy=Strategy(self.store)
        opportunities, critiques, latest=strategy._state()
        reviewers=Reviewers(self.store)._state()
        retired={p['supersedes'] for p in models.values() if p['supersedes']}
        retired_opps={p['supersedes'] for p in opportunities.values() if p['supersedes']}
        result=[]
        for mid, p in models.items():
            gaps=[]; scenarios={}
            for case, scenario in p['scenarios'].items():
                for field, refs in scenario['evidence'].items():
                    if not refs: gaps.append(f'{case}.{field}: missing evidence')
                    for eid, rid in refs.items():
                        current=latest.get(eid)
                        if not current or current[0]!=rid or current[1]['verdict']!='accepted' or current[1].get('assurance')!='authenticated_reviewer_attestation' or not reviewers.get(current[2],{}).get('active'):
                            gaps.append(f'{case}.{field}: evidence review missing, changed or revoked')
                scenarios[case]={**scenario,'projection':project(scenario['values'],p['months'])}
            oid=p['opportunity_id']
            strategy_state='superseded' if oid in retired_opps else strategy._snapshot(opportunities[oid],critiques.get(oid),latest,reviewers)['state']
            state='superseded' if mid in retired else 'reassessment_required' if strategy_state in ('superseded','rejected','reassessment_required') else 'research_required' if gaps else 'evidence_linked_projection'
            result.append({**p,'projection_id':mid,'scenarios':scenarios,'state':state,'strategy_state':strategy_state,'gaps':gaps,'forecast_verified':False,'authorization':'none','external_budget_inr_paise':POLICY['external_budget_inr_paise']})
        return result

    def list(self):
        with self.store.transaction():
            self.store.verify()
            return self._list()
