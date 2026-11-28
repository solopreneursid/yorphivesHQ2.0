"""Observed outcome metrics, not a proxy for commercial success."""
from .lab import Lab, current_review
from .strategy import Strategy
from .flow import Flow
from .agents import worker_state
from .flow import now_seconds


def effectiveness(store):
    with store.transaction():
        store.verify()
        plans,results=Lab(store)._state()
        opps=Strategy(store)._state()[0]
        retired={p['supersedes'] for p in opps.values() if p['supersedes']}
        current=[r for eid,r in results.items() if plans[eid]['opportunity_id'] not in retired and current_review(store,r['evidence_id'])==r['review_id']]
        jobs=Flow(store)._state(); workers=worker_state(store); now=now_seconds()
        rows=[]
        for wid,w in workers.items():
            if not w['active']: continue
            terminal=[j for j in jobs.values() if j.get('worker_id')==wid and j.get('worker_version')==w['version'] and j['state'] in ('succeeded','dead_letter') and now-7*86400 <= j.get('submitted_at',j['due_at']-j['delay']) <= now]
            failures=sum(j['state']=='dead_letter' for j in terminal)
            rows.append({'worker_id':wid,'version':w['version'],'terminal_tasks':len(terminal),'dead_letters':failures,'review_recommended':len(terminal)>=3 and failures*2>=len(terminal)})
        return {'experiments':len(plans),'recorded_outcomes':len(results),'current_reviewed_outcomes':len(current),'threshold_met':sum(r['threshold_met'] for r in current),'threshold_not_met':sum(not r['threshold_met'] for r in current),'reassessment_required':len(results)-len(current),'workers_rolling_7d':rows,'measurement_independently_verified':False,'commercial_success_verified':False,'authorization':'none'}
