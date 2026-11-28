import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from hq.core import Store,DomainError
from hq.flow import now_seconds,Flow
from hq.research import Research
from hq.security import Reviewers
from hq.technology import register,disable,scan
from hq.coordination import plan
from hq.strategy import Strategy,DIMENSIONS
from hq.lab import Lab

class TechnologyLearningTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.store=Store(Path(self.tmp.name)/'hq.db',create=True);self.addCleanup(self.store.db.close)
        self.reviewer=Reviewers(self.store).enroll('fixture reviewer')
    def accept(self,eid):
        return Reviewers(self.store).review(self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],eid,'accepted','fixture')
    def collected(self,sid,body):
        with self.store.transaction():
            eid=self.store.append('evidence','fixture',{'source':'https://example.com/releases','source_id':sid,'observation':body,'origin':'public_https_excerpt','verification':'unreviewed','body_sha256':hashlib.sha256(body.encode()).hexdigest(),'body_bytes':len(body),'media_type':'text/plain','retrieved_at':now_seconds()})
        return eid
    def test_watch_baseline_change_and_revoke(self):
        sid=Research(self.store).register('owner','https://example.com/releases','fixture')['source_id']
        base=self.collected(sid,'Reviewed baseline release notes');self.accept(base)
        watch=register(self.store,'runtime',sid)
        self.assertEqual(scan(self.store)[0]['state'],'baseline_unchanged')
        with self.assertRaises(DomainError):register(self.store,'runtime',sid)
        eid=self.collected(sid,'New release notes, fixture only')
        self.assertEqual(scan(self.store)[0]['state'],'review_or_freshness_required')
        self.accept(eid)
        self.assertEqual(scan(self.store)[0]['state'],'technology_review_candidate')
        self.assertIn(('review_technology_candidate',eid),[(a['kind'],a['record_id']) for a in plan(self.store)['actions']])
        Reviewers(self.store).revoke(self.reviewer['reviewer_id'])
        self.assertEqual(scan(self.store)[0]['state'],'review_or_freshness_required')
        disable(self.store,watch);self.assertEqual(scan(self.store),[])
    def test_learning_in_queued_review(self):
        e=self.store.add_evidence('owner','fixture','reviewed research');self.accept(e)
        def propose(previous=None):
            return Strategy(self.store).propose(title='fixture',customer='fixture',problem='fixture',approach='fixture',counterargument='fixture',validation='fixture',dimensions={d:[e] for d in DIMENSIONS},supersedes=previous)
        old=propose();experiment=Lab(self.store).plan(old,'fixture','responses','count','at_least',5,'fixture')
        result=self.store.add_evidence('owner','measurement','fixture measurement');self.accept(result)
        Lab(self.store).result(experiment,2,result,'fixture not independent')
        new=propose(old)
        Flow(self.store).enqueue('owner','intelligence_review','learning-fixture')
        data=Flow(self.store).run()[0]['output']
        self.assertIn(('review_prior_experiment',experiment),[(a['kind'],a['record_id']) for a in data['actions']])
        self.assertEqual(data['prior_experiment_context'][0]['opportunity_id'],new)
        self.assertFalse(data['prior_experiment_context'][0]['threshold_met'])
        Reviewers(self.store).revoke(self.reviewer['reviewer_id'])
        self.assertIn(('reassess_prior_experiment',experiment),[(a['kind'],a['record_id']) for a in plan(self.store)['actions']])
