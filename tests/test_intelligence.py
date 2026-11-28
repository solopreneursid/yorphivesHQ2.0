import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hq.core import Store, DomainError
from hq.research import Research
from hq.discovery import Discovery
from hq.strategy import Strategy, DIMENSIONS
from hq.security import Reviewers
from hq.lab import Lab
from hq.sentinel import health, evolution
from hq.console import snapshot, render
from hq.flow import now_seconds

class IntelligenceTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.s=Store(Path(t.name)/'hq.sqlite3',create=True);self.addCleanup(self.s.db.close)
    def opportunity(self):
        return Strategy(self.s).propose(title='fixture',customer='fixture',problem='fixture',approach='fixture',counterargument='fixture',validation='fixture',dimensions=dict.fromkeys(DIMENSIONS,[]))
    def enroll(self,url='https://example.com/'):
        return Research(self.s).register('owner',url,'fixture')['source_id']
    def fixture(self,sid):
        with self.s.transaction():
            self.s.append('evidence','yorpresearch',{'source':'https://example.com/','source_id':sid,'origin':'public_https_excerpt','media_type':'text/html','observation':'<a href="/next">Next</a><a href="https://other.example.org/">Other</a><a href="https://127.0.0.1/">private</a><a href="http://example.com/">bad</a><a href="/next">duplicate</a>'})
    def test_discovery_no_authorization(self):
        sid=self.enroll();self.fixture(sid);p=Discovery(self.s).plan()
        self.assertEqual({x['url'] for x in p['candidates']},{'https://example.com/next','https://other.example.org/'})
        self.assertEqual(len(p['sources']),1);self.assertFalse(p['corroboration_verified']);self.assertTrue(all(x['state']=='owner_enrollment_required' for x in p['candidates']))
        Research(self.s).disable('owner',sid);self.assertEqual(Discovery(self.s).plan()['candidates'],[])
    def test_cycle_limits_and_cooldown(self):
        sid=self.enroll();self.enroll('https://example.org/')
        with patch('hq.research.fetch_bounded',return_value={'state':'failed','error':'fixture'}) as fetch:
            result=Discovery(self.s).cycle(1);self.assertEqual(len(result['results']),1);self.assertEqual(fetch.call_count,1)
            self.assertEqual(len(Discovery(self.s).cycle(4)['results']),1);self.assertEqual(fetch.call_count,2)
            self.assertEqual(Discovery(self.s).cycle()['results'],[])
        with self.assertRaises(DomainError):Discovery(self.s).cycle(5)
    def test_automation_default_off_and_revocation(self):
        sid=self.enroll(); r=Research(self.s)
        with patch('hq.research.fetch_bounded') as fetch:
            self.assertEqual(Discovery(self.s).cycle(automatic=True)['state'],'automation_disabled');fetch.assert_not_called()
            r.set_automation(True)
            def revoke(*args):
                r.set_automation(False);r.set_automation(True)
                return {'state':'collected','sha256':'a'*64,'excerpt':'fixture','bytes':7,'media_type':'text/plain'}
            fetch.side_effect=revoke
            result=Discovery(self.s).cycle(automatic=True)['results'][0]
            self.assertEqual(result['state'],'discarded');self.assertEqual(self.s.state()[0],{})
        r.set_automation(False);self.assertFalse(Discovery(self.s).plan()['automation']['enabled'])
    def test_lab_requires_post_registration_evidence(self):
        l=Lab(self.s);oid=self.opportunity();obs=self.s.add_evidence('fixture','fixture','old observation')
        r=Reviewers(self.s).enroll('reviewer');Reviewers(self.s).review(r['reviewer_id'],r['reviewer_credential'],obs,'accepted','fixture')
        eid=l.plan(oid,'h','m','u','at_least',1,'p')
        with self.assertRaises(DomainError):l.result(eid,2,obs,'old')
    def test_budget_and_freshness(self):
        sid=self.enroll();now=now_seconds()
        with self.s.transaction():
            for i in range(8): self.s.append('research_reserved','owner',{'run_id':str(i),'source_id':sid,'started_at':now-61,'state':'reserved'})
        self.assertEqual(Discovery(self.s).plan()['remaining_attempts'],0)
        self.assertEqual(Discovery(self.s).cycle()['results'],[])
        self.assertEqual(health(self.s)['abandoned_research_reservations'],8)
    def test_experiment_preregistration_and_evidence(self):
        oid=self.opportunity();l=Lab(self.s);eid=l.plan(oid,'hypothesis','conversion','basis points','at_least',100,'protocol')
        self.assertEqual(l.list()[0]['state'],'awaiting_result');obs=self.s.add_evidence('fixture','fixture','test measurement')
        with self.assertRaises(DomainError):l.result(eid,200,obs,'limitations')
        r=Reviewers(self.s).enroll('fixture reviewer');Reviewers(self.s).review(r['reviewer_id'],r['reviewer_credential'],obs,'accepted','test only')
        l.result(eid,100,obs,'fixture result');row=l.list()[0];self.assertEqual(row['state'],'threshold_met');self.assertFalse(row['result']['measurement_independently_verified']);self.assertEqual(row['authorization'],'none')
        with self.assertRaises(DomainError):l.result(eid,200,obs,'limitations')
        Reviewers(self.s).revoke(r['reviewer_id']);self.assertEqual(l.list()[0]['state'],'reassessment_required')
    def test_lab_invalid(self):
        l=Lab(self.s);oid=self.opportunity()
        for direction,threshold in [('unknown',1),('at_most',True),('at_least',10**15)]:
            with self.assertRaises(DomainError):l.plan(oid,'h','m','u',direction,threshold,'p')
        self.assertEqual(l.list(),[])
    def test_health_and_advisory_only(self):
        before=self.s.verify();self.assertTrue(health(self.s)['sqlite_quick_check']);self.assertEqual(health(self.s)['alerts'],[])
        r=evolution(self.s);self.assertEqual(r['authorization'],'none');self.assertEqual(r['candidates'][0]['kind'],'research_gap');self.assertEqual(before,self.s.verify())
    def test_evolution_failure_threshold(self):
        from hq.agents import Workforce
        w=Workforce(self.s).configure('owner','fixture','fixture',['integrity_check'])
        with self.s.transaction():
            for i in range(3):
                tid=self.s.append('task_queued','fixture',{'worker_id':w['worker_id'],'worker_version':w['version'],'kind':'integrity_check','key':str(i),'cost_paise':0,'priority':0,'due_at':0})
                self.s.append('task_failed','fixture',{'task_id':tid,'state':'dead_letter','attempts':3})
        self.assertEqual(health(self.s)['dead_letter_tasks'],3);self.assertIn('review_worker_configuration',[c['kind'] for c in evolution(self.s)['candidates']])
    def test_console(self):
        self.enroll();d=snapshot(self.s);self.assertEqual(len(d['research']['sources']),1);self.assertIn('Research, experiments and reliability',render(d))
    def test_backup(self):
        self.enroll();Lab(self.s).plan(self.opportunity(),'fixture','m','u','at_most',1,'p');dest=self.s.path.parent/'backup.sqlite3';self.s.backup(dest)
        with Store(dest) as other:self.assertEqual(Lab(other).list(),Lab(self.s).list());self.assertEqual(Discovery(other).plan(),Discovery(self.s).plan())
