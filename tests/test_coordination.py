import tempfile
import unittest
from pathlib import Path
from hq.core import Store, DomainError
from hq.coordination import plan, select_worker, MAX_ACTIONS
from hq.strategy import Strategy, DIMENSIONS
from hq.security import Reviewers
from hq.agents import Workforce
from hq.scheduler import Scheduler
from hq.flow import Flow


class CoordinationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.s = Store(Path(tmp.name)/'hq.sqlite3', create=True); self.addCleanup(self.s.db.close)

    def worker(self, name='worker', capability='intelligence_review'):
        return Workforce(self.s).configure('owner', name, 'research', [capability], pending_limit=1)

    def schedule(self, name='coordination'):
        return Scheduler(self.s).add('owner', name, 'intelligence_review', 3600, assign_worker=True)

    def test_empty_plan_readonly(self):
        before = self.s.verify(); result = plan(self.s)
        self.assertEqual(before, self.s.verify())
        self.assertEqual({a['kind'] for a in result['actions']}, {'investigate_opportunity_hypotheses','enroll_research_sources'})
        self.assertFalse(result['semantic_opportunity_discovery']); self.assertEqual(result['authorization'],'none')

    def test_evidence_review_revocation(self):
        eid = self.s.add_evidence('contributor','source','observation')
        def pending(): return any(a['record_id']==eid for a in plan(self.s)['actions'])
        self.assertTrue(pending())
        r=Reviewers(self.s).enroll('reviewer'); Reviewers(self.s).review(r['reviewer_id'],r['reviewer_credential'],eid,'accepted','fixture')
        self.assertFalse(pending()); Reviewers(self.s).revoke(r['reviewer_id']); self.assertTrue(pending())

    def test_gated_opportunity(self):
        st=Strategy(self.s); eid=self.s.add_evidence('fixture','source','text')
        r=Reviewers(self.s).enroll('reviewer'); Reviewers(self.s).review(r['reviewer_id'],r['reviewer_credential'],eid,'accepted','fixture')
        oid=st.propose(title='fixture',customer='fixture',problem='fixture',approach='fixture',counterargument='fixture',validation='fixture',dimensions={d:[eid] for d in DIMENSIONS})
        self.assertIn('critical_review_required',[a['kind'] for a in plan(self.s)['actions']])
        c=Reviewers(self.s).enroll('critic'); st.critique(c['reviewer_id'],c['reviewer_credential'],oid,'advance','fixture')
        self.assertIn('prepare_financial_projection',[a['kind'] for a in plan(self.s)['actions']]); self.assertFalse(plan(self.s)['independent_corroboration_verified'])
        Reviewers(self.s).revoke(r['reviewer_id']); self.assertIn('reassessment_required',[a['kind'] for a in plan(self.s)['actions']])

    def test_bounded_plan(self):
        for i in range(40): self.s.add_evidence('fixture','source',str(i))
        p=plan(self.s); self.assertEqual(p['counts']['evidence_review'],32); self.assertEqual(len(p['actions']),MAX_ACTIONS); self.assertGreater(p['remaining_actions'],0)

    def test_assignment_and_execution(self):
        w=self.worker(); self.worker('ineligible','memory_summary'); self.schedule()
        result=Scheduler(self.s).cycle(); self.assertEqual(len(result['attempts']),1)
        job=Flow(self.s).list()[0]; self.assertEqual(job['worker_id'],w['worker_id']); self.assertEqual(job['assignment'],'owner_authorized_schedule'); self.assertEqual(job['state'],'succeeded'); self.assertEqual(job['output']['authorization'],'none')

    def test_no_eligible_worker_does_not_dispatch(self):
        self.worker('ineligible','memory_summary'); self.schedule(); self.assertEqual(Scheduler(self.s).dispatch(),[]); self.assertEqual(Flow(self.s).list(),[])

    def test_capacity_balances_and_caps(self):
        first=self.worker('first'); second=self.worker('second')
        for i in range(3):self.schedule(str(i))
        self.assertEqual(len(Scheduler(self.s).dispatch()),2)
        self.assertEqual({j['worker_id'] for j in Flow(self.s).list()},{first['worker_id'],second['worker_id']});self.assertEqual(Scheduler(self.s).dispatch(),[])

    def test_revoked_schedule_stops_execution(self):
        self.worker(); sid=self.schedule(); Scheduler(self.s).dispatch(); Scheduler(self.s).pause('owner',sid)
        self.assertEqual(Flow(self.s).run()[0]['state'],'dead_letter');self.assertEqual(Flow(self.s).list()[0]['error'],'schedule authority expired')

    def test_worker_revocation_stops_execution(self):
        w=self.worker(); self.schedule(); Scheduler(self.s).dispatch(); Workforce(self.s).suspend('owner',w['worker_id'])
        self.assertEqual(Flow(self.s).run(),[]);self.assertEqual(Flow(self.s).list()[0]['state'],'canceled')

    def test_invalid_routing(self):
        for kind, priority in [('memory_summary',0),('intelligence_review',4)]:
            with self.assertRaises(DomainError): Scheduler(self.s).add('owner','invalid',kind,60,priority=priority,assign_worker=True)

    def test_ordinary_schedule_does_not_assign(self):
        self.worker(); Scheduler(self.s).add('owner','unassigned','intelligence_review',60);Scheduler(self.s).dispatch(); self.assertNotIn('worker_id',Flow(self.s).list()[0])

    def test_daily_quota(self):
        from hq.agents import MAX_WORKER_DAILY_TASKS
        from hq.flow import now_seconds
        w=self.worker(); self.schedule()
        with self.s.transaction():
            for i in range(MAX_WORKER_DAILY_TASKS):
                tid=self.s.append('task_queued','fixture',{'worker_id':w['worker_id'],'worker_version':w['version'],'kind':'intelligence_review','key':str(i),'cost_paise':0,'priority':0,'due_at':now_seconds(),'delay':0})
                self.s.append('task_succeeded','fixture',{'task_id':tid,'state':'succeeded','attempts':1})
        self.assertEqual(Scheduler(self.s).dispatch(),[])
