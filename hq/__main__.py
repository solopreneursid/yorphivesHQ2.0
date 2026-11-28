import argparse
import json
import sqlite3
import sys
from .core import Store, DomainError
from .flow import Flow, HANDLERS
from .scheduler import Scheduler, DEFAULT_STORAGE_LIMIT
from .agents import Workforce
from .mind import Mind
from .security import private_database, owner_gate, enroll_owner, rotate_owner, read_credential, Reviewers, enroll_recovery, recover_owner
from .research import Research
from .benchmark import qualify
from .strategy import Strategy, DIMENSIONS
from .console import make_server
from .finance import Finance
from .discovery import Discovery
from .lab import Lab
from .sentinel import health, evolution
from .evolution import Evolution, CHECKS
from .corroboration import Corroboration
from .archive import archive, verify_archive
from .accounting import Accounting
from .semantic import Semantic
from .effectiveness import effectiveness
from .candidate import compare
from .retention import retention_plan
from .coordination import plan as coordination_plan
import getpass
from pathlib import Path
from .broker import serve as serve_broker

def main(argv=None):
    parser = argparse.ArgumentParser(description='yorphivesHQ2.0 local strategic core')
    parser.add_argument('--db', default='data/hq.sqlite3')
    cmds = parser.add_subparsers(dest='command', required=True)
    p=cmds.add_parser('archive-retention'); p.add_argument('directory'); p.add_argument('--keep',type=int,default=3)
    cmds.add_parser('semantic-list')
    cmds.add_parser('effectiveness')
    p=cmds.add_parser('semantic-generate'); p.add_argument('evidence_id'); p.add_argument('model')
    p=cmds.add_parser('candidate-test'); p.add_argument('candidate_id'); p.add_argument('baseline'); p.add_argument('candidate'); p.add_argument('fixture'); p.add_argument('expected')
    for name in ('init', 'status', 'verify', 'list'):
        cmds.add_parser(name)
    for name in ('export', 'backup'):
        cmds.add_parser(name).add_argument('destination')
    p = cmds.add_parser('evidence'); p.add_argument('--actor', required=True); p.add_argument('--source', required=True); p.add_argument('--observation', required=True)
    p = cmds.add_parser('review'); p.add_argument('--actor', required=True); p.add_argument('--evidence-id', required=True); p.add_argument('--verdict', choices=['accepted', 'rejected'], required=True); p.add_argument('--rationale', required=True)
    p = cmds.add_parser('recommend'); p.add_argument('--actor', required=True); p.add_argument('--title', required=True); p.add_argument('--thesis', required=True); p.add_argument('--counterargument', required=True); p.add_argument('--evidence-id', action='append', required=True)
    p = cmds.add_parser('authorize'); p.add_argument('--actor', required=True); p.add_argument('--action', required=True); p.add_argument('--cost-paise', type=int, default=0)
    p = cmds.add_parser('task-enqueue')
    p.add_argument('--actor', required=True)
    p.add_argument('--kind', required=True, choices=sorted(HANDLERS))
    p.add_argument('--key', required=True)
    p.add_argument('--priority', type=int, default=0)
    p.add_argument('--delay', type=int, default=0)
    p.add_argument('--cost-paise', type=int, default=0)
    cmds.add_parser('task-list')
    cmds.add_parser('task-run').add_argument('--limit', type=int, default=1)
    p = cmds.add_parser('schedule-add')
    p.add_argument('--actor', required=True)
    p.add_argument('--name', required=True)
    p.add_argument('--kind', required=True, choices=sorted(HANDLERS))
    p.add_argument('--interval', required=True, type=int)
    p.add_argument('--priority', type=int, default=0)
    p.add_argument('--assign-worker', action='store_true')
    p = cmds.add_parser('schedule-pause')
    p.add_argument('--actor', required=True)
    p.add_argument('--schedule-id', required=True)
    cmds.add_parser('schedule-list')
    for name in ('scheduler-tick', 'scheduler-run'):
        p = cmds.add_parser(name)
        p.add_argument('--batch', type=int, default=4)
        p.add_argument('--storage-limit', type=int, default=DEFAULT_STORAGE_LIMIT)
        if name == 'scheduler-run':
            p.add_argument('--seconds', type=int, default=300)
            p.add_argument('--poll', type=int, default=60)
    for name in ('worker-add', 'worker-revise'):
        p = cmds.add_parser(name)
        p.add_argument('--actor', required=True)
        if name == 'worker-revise': p.add_argument('--worker-id', required=True)
        p.add_argument('--name', required=True)
        p.add_argument('--role', required=True)
        p.add_argument('--capability', action='append', required=True, choices=sorted(HANDLERS))
        p.add_argument('--pending-limit', type=int, default=2)
    p = cmds.add_parser('worker-suspend')
    p.add_argument('--actor', required=True)
    p.add_argument('--worker-id', required=True)
    cmds.add_parser('worker-list')
    p = cmds.add_parser('worker-submit')
    p.add_argument('--worker-id', required=True)
    p.add_argument('--kind', required=True, choices=sorted(HANDLERS))
    p.add_argument('--key', required=True)
    p.add_argument('--priority', type=int, default=0)
    p.add_argument('--delay', type=int, default=0)
    p = cmds.add_parser('broker-run'); p.add_argument('--socket', required=True); p.add_argument('--seconds', type=int, default=300); p.add_argument('--max-requests', type=int, default=1000)
    cmds.add_parser('owner-enroll')
    cmds.add_parser('model-list')
    cmds.add_parser('inference-usage')
    p = cmds.add_parser('model-register')
    p.add_argument('--actor', required=True); p.add_argument('--id', required=True)
    p.add_argument('--runner', required=True); p.add_argument('--weights', required=True); p.add_argument('--license', required=True)
    p.add_argument('--cpu', type=int, default=10); p.add_argument('--wall', type=int, default=30); p.add_argument('--memory', type=int, default=512)
    p = cmds.add_parser('model-disable'); p.add_argument('--actor', required=True); p.add_argument('--id', required=True)
    p = cmds.add_parser('infer'); p.add_argument('--actor', required=True); p.add_argument('--model', default='memory-summary'); p.add_argument('--prompt', default='Summarize organizational memory')
    p = cmds.add_parser('model-qualify'); p.add_argument('--model', required=True)
    cmds.add_parser('owner-rotate')
    cmds.add_parser('owner-recovery-enroll')
    cmds.add_parser('owner-recover')
    p = cmds.add_parser('reviewer-enroll'); p.add_argument('--name', required=True)
    p = cmds.add_parser('reviewer-revoke'); p.add_argument('--reviewer-id', required=True)
    p = cmds.add_parser('review-authenticated'); p.add_argument('--reviewer-id', required=True); p.add_argument('--evidence-id', required=True); p.add_argument('--verdict', choices=['accepted','rejected'], required=True); p.add_argument('--rationale', required=True)
    cmds.add_parser('research-status')
    p = cmds.add_parser('research-add'); p.add_argument('--url', required=True); p.add_argument('--rationale', required=True)
    for name in ('research-disable', 'research-collect'):
        p = cmds.add_parser(name); p.add_argument('--source-id', required=True)
    p = cmds.add_parser('strategy-propose')
    for field in ('title','customer','problem','approach','counterargument','validation'):
        p.add_argument('--'+field, required=True)
    for dimension in DIMENSIONS:
        p.add_argument('--'+dimension, action='append', default=[])
    p.add_argument('--supersedes')
    p = cmds.add_parser('strategy-critique'); p.add_argument('--reviewer-id',required=True); p.add_argument('--opportunity-id',required=True); p.add_argument('--verdict',choices=['advance','revise','reject'],required=True); p.add_argument('--rationale',required=True)
    cmds.add_parser('strategy-list')
    p = cmds.add_parser('finance-project'); p.add_argument('--opportunity-id',required=True); p.add_argument('--title',required=True); p.add_argument('--months',type=int,required=True); p.add_argument('--input',required=True); p.add_argument('--supersedes')
    cmds.add_parser('finance-list')
    p = cmds.add_parser('console-run'); p.add_argument('--port',type=int,default=8765)
    for name in ('research-plan','lab-list','health','evolution-review','research-tick','research-auto-enable','research-auto-disable','coordination-plan'):
        cmds.add_parser(name)
    p=cmds.add_parser('research-cycle'); p.add_argument('--limit',type=int,default=2)
    p=cmds.add_parser('lab-plan')
    for field in ('opportunity-id','hypothesis','metric','unit','protocol'):
        p.add_argument('--'+field,required=True)
    p.add_argument('--direction',choices=['at_least','at_most'],required=True); p.add_argument('--threshold',type=int,required=True)
    p=cmds.add_parser('lab-result'); p.add_argument('--experiment-id',required=True); p.add_argument('--observed',type=int,required=True); p.add_argument('--evidence-id',required=True); p.add_argument('--limitations',required=True)
    cmds.add_parser('update-list')
    p=cmds.add_parser('update-propose')
    for field in ('component','rationale','license','origin','baseline','candidate'): p.add_argument('--'+field,required=True)
    p=cmds.add_parser('update-report')
    for field in ('candidate-id','baseline','candidate',*CHECKS): p.add_argument('--'+field,required=True)
    for field in ('baseline-cpu-ms','candidate-cpu-ms','baseline-peak-kib','candidate-peak-kib'): p.add_argument('--'+field,required=True,type=int)
    p=cmds.add_parser('update-critique'); p.add_argument('--candidate-id',required=True); p.add_argument('--reviewer-id',required=True); p.add_argument('--verdict',choices=['advance','reject'],required=True); p.add_argument('--rationale',required=True)
    p=cmds.add_parser('update-decide')
    for field in ('candidate-id','baseline','candidate','rationale'): p.add_argument('--'+field,required=True)
    p.add_argument('--verdict',choices=['recommend_manual_release','reject'],required=True)
    p=cmds.add_parser('update-followup')
    for field in ('candidate-id','evidence-id','lesson'): p.add_argument('--'+field,required=True)
    p.add_argument('--outcome',choices=['observed_success','observed_regression','observed_rollback'],required=True)
    cmds.add_parser('claim-list')
    p=cmds.add_parser('claim-register'); p.add_argument('--statement',required=True)
    p=cmds.add_parser('claim-attest')
    for field in ('claim-id','evidence-id','reviewer-id','publisher','rationale'): p.add_argument('--'+field,required=True)
    p.add_argument('--stance',choices=['supports','contradicts','unclear'],required=True)
    cmds.add_parser('archive-create').add_argument('directory')
    p=cmds.add_parser('archive-verify'); p.add_argument('directory'); p.add_argument('--expected-head')
    cmds.add_parser('cash-list')
    p=cmds.add_parser('cash-record')
    for field in ('reference','day','evidence-id','description'): p.add_argument('--'+field,required=True)
    p.add_argument('--direction',choices=['inflow','outflow'],required=True); p.add_argument('--paise',type=int,required=True); p.add_argument('--reverses')
    a = parser.parse_args(argv)
    try:
        # Archive verification is OS-owner-only and independent of the live DB;
        # a broken or missing live journal must not block a restore drill.
        if a.command == 'archive-verify':
            print(json.dumps(verify_archive(a.directory,a.expected_head),indent=2,ensure_ascii=False))
            return 0
        fresh_init = a.command == 'init' and not Path(a.db).exists()
        private_database(a.db, creating=a.command == 'init')
        with Store(a.db, create=a.command == 'init') as store:
            if a.command not in ('owner-enroll', 'owner-rotate', 'owner-recovery-enroll', 'owner-recover', 'review-authenticated', 'strategy-critique', 'update-critique', 'claim-attest') and not fresh_init:
                owner_gate(store, a.command)
            if a.command == 'archive-retention': result=retention_plan(a.directory,a.keep)
            elif a.command == 'semantic-list': result=Semantic(store).list()
            elif a.command == 'semantic-generate': result=Semantic(store).generate(a.evidence_id,a.model)
            elif a.command == 'effectiveness': result=effectiveness(store)
            elif a.command == 'candidate-test': result=compare(store,a.candidate_id,a.baseline,a.candidate,a.fixture,a.expected)
            elif a.command == 'cash-list': result=Accounting(store).list()
            elif a.command == 'cash-record': result={'entry_id':Accounting(store).record(a.reference,a.day,a.direction,a.paise,a.evidence_id,a.description,a.reverses)}
            elif a.command == 'archive-create': result=archive(store,a.directory)
            elif a.command == 'claim-list': result=Corroboration(store).list()
            elif a.command == 'claim-register': result={'claim_id':Corroboration(store).register(a.statement)}
            elif a.command == 'claim-attest': result={'event_id':Corroboration(store).attest(a.claim_id,a.evidence_id,a.reviewer_id,read_credential('Reviewer credential'),a.stance,a.publisher,a.rationale)}
            elif a.command == 'update-list': result=Evolution(store).list()
            elif a.command == 'update-propose': result={'candidate_id':Evolution(store).propose(a.component,a.rationale,a.license,a.origin,a.baseline,a.candidate)}
            elif a.command == 'update-report': result={'event_id':Evolution(store).report(a.candidate_id,a.baseline,a.candidate,{k:getattr(a,k) for k in CHECKS},a.baseline_cpu_ms,a.candidate_cpu_ms,a.baseline_peak_kib,a.candidate_peak_kib)}
            elif a.command == 'update-critique': result={'event_id':Evolution(store).critique(a.candidate_id,a.reviewer_id,read_credential('Reviewer credential'),a.verdict,a.rationale)}
            elif a.command == 'update-decide': result={'event_id':Evolution(store).decide(a.candidate_id,a.baseline,a.candidate,a.verdict,a.rationale)}
            elif a.command == 'update-followup': result={'event_id':Evolution(store).followup(a.candidate_id,a.outcome,a.evidence_id,a.lesson)}
            elif a.command == 'strategy-propose':
                result = {'opportunity_id': Strategy(store).propose(title=a.title,customer=a.customer,problem=a.problem,approach=a.approach,counterargument=a.counterargument,validation=a.validation,dimensions={d:getattr(a,d) for d in DIMENSIONS},supersedes=a.supersedes)}
            elif a.command == 'strategy-critique': result = {'event_id': Strategy(store).critique(a.reviewer_id,read_credential('Reviewer credential'),a.opportunity_id,a.verdict,a.rationale)}
            elif a.command == 'strategy-list': result = Strategy(store).list()
            elif a.command == 'finance-project':
                with Path(a.input).open('rb') as handle: raw=handle.read(65537)
                if len(raw)>65536: raise DomainError('financial input exceeds 64 KiB')
                try: scenarios=json.loads(raw)
                except (ValueError,UnicodeError,RecursionError) as exc: raise DomainError('invalid financial JSON') from exc
                result={'projection_id':Finance(store).create(a.opportunity_id,a.title,a.months,scenarios,a.supersedes)}
            elif a.command == 'research-plan': result=Discovery(store).plan()
            elif a.command == 'coordination-plan': result=coordination_plan(store)
            elif a.command == 'research-cycle': result=Discovery(store).cycle(a.limit)
            elif a.command == 'research-tick': result=Discovery(store).cycle(2,automatic=True)
            elif a.command in ('research-auto-enable','research-auto-disable'): result=Research(store).set_automation(a.command=='research-auto-enable')
            elif a.command == 'lab-plan': result={'experiment_id':Lab(store).plan(a.opportunity_id,a.hypothesis,a.metric,a.unit,a.direction,a.threshold,a.protocol)}
            elif a.command == 'lab-result': result={'event_id':Lab(store).result(a.experiment_id,a.observed,a.evidence_id,a.limitations)}
            elif a.command == 'lab-list': result=Lab(store).list()
            elif a.command == 'health': result=health(store)
            elif a.command == 'evolution-review': result=evolution(store)
            elif a.command == 'finance-list': result=Finance(store).list()
            elif a.command == 'console-run':
                with make_server(a.db,a.port) as server:
                    print(f'Local console: http://127.0.0.1:{server.server_port}/ (owner credential required)',file=sys.stderr,flush=True)
                    server.serve_forever()
                result = {'state':'stopped'}
            elif a.command == 'broker-run': result = serve_broker(store, a.socket, seconds=a.seconds, max_requests=a.max_requests)
            elif a.command == 'owner-enroll': result = enroll_owner(store)
            elif a.command == 'owner-rotate': result = rotate_owner(store, read_credential('Current owner credential'))
            elif a.command == 'owner-recovery-enroll': result = enroll_recovery(store, read_credential('Current owner credential'))
            elif a.command == 'owner-recover': result = recover_owner(store, read_credential('Recovery credential'))
            elif a.command == 'reviewer-enroll': result = Reviewers(store).enroll(a.name)
            elif a.command == 'reviewer-revoke': result = {'event_id': Reviewers(store).revoke(a.reviewer_id)}
            elif a.command == 'review-authenticated': result = {'event_id': Reviewers(store).review(a.reviewer_id, read_credential('Reviewer credential'), a.evidence_id, a.verdict, a.rationale)}
            elif a.command == 'research-status': result = Research(store).status()
            elif a.command == 'research-add': result = Research(store).register('local-os-owner', a.url, a.rationale)
            elif a.command == 'research-disable': result = {'event_id': Research(store).disable('local-os-owner', a.source_id)}
            elif a.command == 'research-collect': result = Research(store).collect('local-os-owner', a.source_id)
            elif a.command == 'model-qualify': result = qualify(store, 'local-os-owner', a.model)
            elif a.command == 'model-list': result = Mind(store).models()
            elif a.command == 'inference-usage': result = Mind(store).usage()
            elif a.command == 'model-register': result = Mind(store).register(a.actor, a.id, a.runner, a.weights, a.license, cpu=a.cpu, wall=a.wall, memory=a.memory)
            elif a.command == 'model-disable': result = {'event_id': Mind(store).disable(a.actor, a.id)}
            elif a.command == 'infer': result = Mind(store).infer(a.actor, a.model, a.prompt)
            elif a.command in ('init', 'status'): result = store.status()
            elif a.command == 'verify': result = store.verify()
            elif a.command == 'list': result = store.rows()
            elif a.command == 'evidence': result = {'event_id': store.add_evidence(a.actor, a.source, a.observation)}
            elif a.command == 'review': result = {'event_id': store.review(a.actor, a.evidence_id, a.verdict, a.rationale)}
            elif a.command == 'recommend': result = {'event_id': store.recommend(a.actor, a.title, a.thesis, a.counterargument, a.evidence_id)}
            elif a.command == 'authorize': result = store.authorize(a.actor, a.action, a.cost_paise)
            elif a.command == 'export': store.export(a.destination); result = {'exported': a.destination}
            elif a.command == 'backup': result = store.backup(a.destination)
            elif a.command == 'task-enqueue': result = Flow(store).enqueue(a.actor, a.kind, a.key, priority=a.priority, delay=a.delay, cost_paise=a.cost_paise)
            elif a.command == 'task-list': result = Flow(store).list()
            elif a.command == 'task-run': result = Flow(store).run(a.limit)
            elif a.command == 'schedule-add': result = {'schedule_id': Scheduler(store).add(a.actor, a.name, a.kind, a.interval, priority=a.priority, assign_worker=a.assign_worker)}
            elif a.command == 'schedule-pause': result = {'event_id': Scheduler(store).pause(a.actor, a.schedule_id)}
            elif a.command == 'schedule-list': result = Scheduler(store).list()
            elif a.command == 'scheduler-tick': result = Scheduler(store).cycle(batch=a.batch, storage_limit=a.storage_limit)
            elif a.command in ('worker-add', 'worker-revise'):
                result = Workforce(store).configure(a.actor, a.name, a.role, a.capability, pending_limit=a.pending_limit, worker_id=getattr(a, 'worker_id', None))
            elif a.command == 'worker-suspend': result = {'event_id': Workforce(store).suspend(a.actor, a.worker_id)}
            elif a.command == 'worker-list': result = Workforce(store).list()
            elif a.command == 'worker-submit':
                credential = getpass.getpass('Worker credential: ') if sys.stdin.isatty() else sys.stdin.readline(130).rstrip('\r\n')
                result = Workforce(store).submit(a.worker_id, credential, a.kind, a.key, priority=a.priority, delay=a.delay)
            elif a.command == 'scheduler-run': result = Scheduler(store).serve(seconds=a.seconds, poll=a.poll, batch=a.batch, storage_limit=a.storage_limit, emit=lambda row: print(json.dumps(row), file=sys.stderr, flush=True))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if a.command == 'authorize' and not result['allowed']: return 3
        if a.command == 'infer' and result['state'] != 'succeeded': return 1
        if a.command == 'model-qualify' and result['passed'] != result['total']: return 1
        if a.command == 'research-collect' and result['state'] not in ('collected','duplicate','unchanged'): return 1
        return 0
    except KeyboardInterrupt:
        print('interrupted; committed tasks remain durable', file=sys.stderr)
        return 130
    except (DomainError, OSError, sqlite3.Error) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
