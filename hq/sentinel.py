"""Read-only operational health and evidence-based evolution proposals."""
from .flow import Flow, now_seconds
from .scheduler import Scheduler, DEFAULT_STORAGE_LIMIT
from .agents import worker_state
from .research import Research
from .strategy import Strategy


def health(store):
    with store.transaction():
        journal=store.verify()
        integrity=store.db.execute('PRAGMA quick_check').fetchall()
        healthy=len(integrity)==1 and integrity[0][0]=='ok'
        jobs=Flow(store)._state(); schedules=Scheduler(store)._state(); sources,runs=Research(store)._state()
        now=now_seconds(); size=Scheduler(store).storage_bytes()
        alerts=[]
        if not healthy: alerts.append('sqlite_integrity_failed')
        if size>=DEFAULT_STORAGE_LIMIT: alerts.append('storage_high_water')
        dead=sum(j['state']=='dead_letter' for j in jobs.values())
        if dead: alerts.append('dead_letter_tasks')
        overdue=sum(s['active'] and s['next_due']<now-2*s['interval'] for s in schedules.values())
        if overdue: alerts.append('overdue_schedules')
        abandoned=sum(r['state']=='reserved' and now-r['started_at']>60 for r in runs.values())
        if abandoned: alerts.append('abandoned_research_reservations')
        return {'journal':journal,'sqlite_quick_check':healthy,'storage_bytes':size,'dead_letter_tasks':dead,'overdue_schedules':overdue,'abandoned_research_reservations':abandoned,'alerts':alerts,'host_supervision_verified':False}


def evolution(store):
    """Generate review candidates only; never modify workforce, code or permissions."""
    with store.transaction():
        store.verify(); jobs=Flow(store)._state(); workers=worker_state(store); candidates=[]
        for wid,w in workers.items():
            if not w['active']: continue
            own=[j for j in jobs.values() if j.get('worker_id')==wid and j.get('worker_version')==w['version']]
            terminal=[j for j in own if j['state'] in ('succeeded','dead_letter')]
            failures=sum(j['state']=='dead_letter' for j in terminal)
            if len(terminal)>=3 and failures*2>=len(terminal):
                candidates.append({'kind':'review_worker_configuration','worker_id':wid,'worker_version':w['version'],'terminal_tasks':len(terminal),'dead_letters':failures,'rationale':'Investigate repeated failures before changing capabilities.'})
        opportunities,_,_=Strategy(store)._state()
        if not opportunities: candidates.append({'kind':'research_gap','rationale':'No registered strategic hypotheses; research before committing resources.'})
        return {'candidates':candidates,'authorization':'none','execution':'not_permitted','software_update_validation':'not_implemented'}
