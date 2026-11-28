"""Local, deterministic intelligence triage. No claims of semantic verification."""
import json
from urllib.parse import urlsplit
from .strategy import Strategy
from .security import Reviewers
from .finance import Finance
from .lab import Lab
from .research import Research
from .flow import now_seconds
from .technology import scan_in_transaction
from .semantic import qualified, evidence_input
from .core import DomainError

MAX_REVIEW_EVIDENCE = 32
MAX_ACTIONS = 24


def review_in_transaction(store):
    """Called by the atomic local queue, or a trusted read-only wrapper.

    Select recent evidence for review; route existing hypotheses through the
    strategy, finance and experiment gates. Do not invent opportunities,
    interpret untrusted excerpts as commands, or accept evidence automatically.
    """
    strategy = Strategy(store)
    opportunities, critiques, latest = strategy._state()
    reviewers = Reviewers(store)._state()
    sources, _ = Research(store)._state()
    retired = {p['supersedes'] for p in opportunities.values() if p['supersedes']}
    finance = Finance(store)._list()
    plans, outcomes = Lab(store)._state()
    actions = []
    def add(priority, kind, ref=None):
        actions.append({'priority': priority, 'kind': kind, 'record_id': ref})
    counts = {'evidence_review': 0, 'source_disabled': 0, 'opportunities': 0}
    hosts = set()
    # Persist a scan cursor only through successful queued review results, not read-only dashboard access.
    previous = store.db.execute("SELECT json_extract(payload,'$.output.next_evidence_cursor') FROM events WHERE kind='task_succeeded' AND json_extract(payload,'$.output.mode')='deterministic_triage' ORDER BY seq DESC LIMIT 1").fetchone()
    cursor = (previous[0] or 0) if previous else 0
    rows = list(store.db.execute("SELECT seq,event_id,payload FROM events WHERE kind='evidence' AND seq>? ORDER BY seq LIMIT ?", (cursor,MAX_REVIEW_EVIDENCE)))
    if not rows and cursor:
        cursor=0
        rows=list(store.db.execute("SELECT seq,event_id,payload FROM events WHERE kind='evidence' ORDER BY seq LIMIT ?", (MAX_REVIEW_EVIDENCE,)))
    next_cursor=rows[-1]['seq'] if rows else 0
    for row in rows:
        eid, e = row['event_id'], json.loads(row['payload'])
        r = latest.get(eid)
        if e.get('origin') == 'public_https_excerpt':
            if not sources.get(e.get('source_id'), {}).get('enabled'):
                counts['source_disabled'] += 1
                continue
            try:
                host = urlsplit(e['source']).hostname
            except ValueError:
                host = None
            if host: hosts.add(host)
        if not r or r[1].get('assurance') != 'authenticated_reviewer_attestation' or not reviewers.get(r[2], {}).get('active'):
            counts['evidence_review'] += 1
            add(2, 'review_evidence', eid)
    # Generate bounded, record-bound review actions; never accept a draft or apply a lesson.
    qualification_cache={}
    for row in store.db.execute("SELECT event_id,payload FROM events WHERE kind='semantic_draft' ORDER BY seq LIMIT 64"):
        p=json.loads(row['payload'])
        try:
            mid=p['model_id']
            if mid not in qualification_cache:qualification_cache[mid]=qualified(store,mid)
            current=evidence_input(store,p['evidence_id'])['review_id']==p['review_id'] and qualification_cache[mid]
        except DomainError:current=False
        add(2 if current else 1,'review_semantic_hypothesis' if current else 'reassess_semantic_hypothesis',row['event_id'])
    technology=scan_in_transaction(store)
    for watch in technology:
        if watch['state']=='technology_review_candidate':add(3,'review_technology_candidate',watch['evidence_id'])
    learning=[]
    for oid, p in opportunities.items():
        if oid in retired: continue
        counts['opportunities'] += 1
        state = strategy._snapshot(p, critiques.get(oid), latest, reviewers)['state']
        if state == 'rejected': continue
        ancestor=p.get('supersedes');lineage=set()
        while ancestor and ancestor not in lineage and len(lineage)<64:
            lineage.add(ancestor);ancestor=opportunities[ancestor].get('supersedes')
        for eid,result in outcomes.items():
            if plans[eid]['opportunity_id'] not in lineage:continue
            review=latest.get(result['evidence_id'])
            current=bool(review and review[0]==result['review_id'] and review[1].get('verdict')=='accepted' and review[1].get('assurance')=='authenticated_reviewer_attestation' and reviewers.get(review[2],{}).get('active'))
            add(2 if current else 1,'review_prior_experiment' if current else 'reassess_prior_experiment',eid)
            learning.append({'opportunity_id':oid,'experiment_id':eid,'review_id':result['review_id'],'threshold_met':result['threshold_met'],'current':current,'requires_transferability_review':True})
        if state != 'founder_review_candidate':
            add(1, state, oid)
            continue
        current = [f for f in finance if f['opportunity_id'] == oid and f['state'] != 'superseded']
        if not current:
            add(3, 'prepare_financial_projection', oid)
            continue
        if not any(f['state'] == 'evidence_linked_projection' for f in current):
            add(2, 'review_financial_assumptions', oid)
            continue
        experiments = [(eid, outcomes.get(eid)) for eid, plan in plans.items() if plan['opportunity_id'] == oid]
        if not experiments:
            add(3, 'prepare_experiment_protocol', oid)
            continue
        for eid, result in experiments:
            if not result:
                add(3, 'collect_experiment_result', eid)
            else:
                review = latest.get(result['evidence_id'])
                if not review or review[0] != result['review_id'] or review[1].get('verdict') != 'accepted' or review[1].get('assurance') != 'authenticated_reviewer_attestation' or not reviewers.get(review[2], {}).get('active'):
                    add(1, 'reassess_experiment_result', eid)
                else:
                    add(4, 'review_experiment_outcome', eid)
    if not counts['opportunities']:
        add(4, 'investigate_opportunity_hypotheses')
    if not any(s['enabled'] for s in sources.values()):
        add(3, 'enroll_research_sources')
    actions.sort(key=lambda a: (a['priority'], a['kind'], a['record_id'] or ''))
    return {'mode':'deterministic_triage','counts':counts,'recent_evidence_limit':MAX_REVIEW_EVIDENCE,'evidence_cursor':cursor,'next_evidence_cursor':next_cursor,
            'observed_https_host_count':len(hosts),'independent_corroboration_verified':False,
            'technology_watches':len(technology),'prior_experiment_context':learning[:16], 'omitted_learning_context':max(0,len(learning)-16),
            'actions':actions[:MAX_ACTIONS], 'remaining_actions':max(0,len(actions)-MAX_ACTIONS),
            'authorization':'none','external_spend_paise':0,'semantic_opportunity_discovery':False}


def plan(store):
    with store.transaction():
        store.verify()
        return review_in_transaction(store)


def select_worker(store, kind, jobs, priority):
    """Trusted scheduler routing; no credentials are read or impersonated.

    Only for schedules explicitly configured for workforce routing by owner.
    Respect the existing generation, pending and rolling daily limits.
    """
    from .agents import worker_state, MAX_WORKER_DAILY_TASKS, MAX_WORKER_PRIORITY, DAY_SECONDS
    if priority > MAX_WORKER_PRIORITY: return None
    candidates = []
    now = now_seconds()
    for wid, worker in worker_state(store).items():
        if not worker['active'] or kind not in worker['capabilities']: continue
        own = [j for j in jobs.values() if j.get('worker_id') == wid]
        pending = sum(j['state'] == 'pending' for j in own)
        recent = sum(j.get('submitted_at', j['due_at'] - j['delay']) > now - DAY_SECONDS for j in own)
        if pending >= worker['pending_limit'] or recent >= MAX_WORKER_DAILY_TASKS: continue
        candidates.append((pending, recent, wid, worker))
    return min(candidates, key=lambda x:x[:3])[3] if candidates else None
