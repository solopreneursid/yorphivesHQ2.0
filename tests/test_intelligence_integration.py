import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hq.core import Store, DomainError
from hq.flow import now_seconds
from hq.research import Research
from hq.security import Reviewers
from hq.intelligence import source_profile, compare_claim, comparison_status, learning_context, parse_comparison
from hq.variance import period, cash_variance


class IntelligenceIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'hq.db',create=True);self.addCleanup(self.store.db.close)
        self.reviewer=Reviewers(self.store).enroll('test reviewer')
    def record(self,kind,p):
        with self.store.transaction(): return self.store.append(kind,'test-fixture',p)
    def accept(self,eid):
        return Reviewers(self.store).review(self.reviewer['reviewer_id'],self.reviewer['reviewer_credential'],eid,'accepted','fixture reviewed')
    def source(self,host,body,age=0):
        url='https://'+host+'/report';sid=Research(self.store).register('owner',url,'test source')['source_id']
        eid=self.record('evidence',{'source':url,'observation':body,'origin':'public_https_excerpt','verification':'unreviewed','source_id':sid,'body_sha256':hashlib.sha256(body.encode()).hexdigest(),'body_bytes':len(body),'media_type':'text/plain','retrieved_at':now_seconds()-age})
        self.accept(eid);return sid,eid
    def test_credibility_is_not_truth(self):
        sid,eid=self.source('example.com','A sufficiently long public excerpt')
        p=source_profile(self.store,eid);self.assertTrue(p['eligible_for_comparison']);self.assertFalse(p['factual_accuracy_verified']);self.assertFalse(p['publisher_independence_verified'])
        Research(self.store).disable('owner',sid);self.assertFalse(source_profile(self.store,eid)['eligible_for_comparison'])
    def test_duplicates_and_old_collection(self):
        _,a=self.source('example.com','Identical public excerpt for testing');_,b=self.source('example.org','Identical public excerpt for testing',age=31*86400)
        self.assertIn('identical_body_elsewhere',source_profile(self.store,a)['flags']);self.assertFalse(source_profile(self.store,b)['eligible_for_comparison'])
    def test_comparison_draft_and_revocation(self):
        _,a=self.source('example.com','Public excerpt supports this claim');_,b=self.source('example.org','Other evidence contradicts this claim')
        claim=self.record('claim_registered',{'statement':'Test claim'})
        output=json.dumps({'assessments':[{'evidence_id':a,'stance':'supports','quote':'Public excerpt supports','rationale':'Fixture only'},{'evidence_id':b,'stance':'contradicts','quote':'Other evidence contradicts','rationale':'Fixture only'}],'limitations':'Not independent confirmation'})
        with patch('hq.intelligence._qualified_id',return_value='qualification-fixture'),patch('hq.intelligence.Mind.infer',return_value={'state':'succeeded','assurance':'unverified_model_draft','run_id':'fixture-run','output':output}):
            first=compare_claim(self.store,claim,[a,b],'fixture-model');self.assertTrue(first['created']);self.assertFalse(compare_claim(self.store,claim,[b,a],'fixture-model')['created']);self.assertEqual(comparison_status(self.store,first['comparison_id'])['state'],'unverified_model_draft')
            Reviewers(self.store).revoke(self.reviewer['reviewer_id']);self.assertEqual(comparison_status(self.store,first['comparison_id'])['state'],'reassessment_required')
    def test_revoke_during_inference(self):
        sid,a=self.source('example.com','Public excerpt supports this claim');_,b=self.source('example.org','Other evidence contradicts this claim');claim=self.record('claim_registered',{'statement':'Test claim'})
        def run(*args):
            Research(self.store).disable('owner',sid)
            return {'state':'succeeded','assurance':'unverified_model_draft','run_id':'fixture-run','output':json.dumps({'assessments':[{'evidence_id':a,'stance':'supports','quote':'Public excerpt supports','rationale':'Fixture'},{'evidence_id':b,'stance':'unclear','quote':'Other evidence contradicts','rationale':'Fixture'}],'limitations':'Fixture'})}
        with patch('hq.intelligence._qualified_id',return_value='qualification-fixture'),patch('hq.intelligence.Mind.infer',side_effect=run),self.assertRaises(DomainError):compare_claim(self.store,claim,[a,b],'model')
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM events WHERE kind='semantic_comparison'").fetchone()[0],0)
    def test_fabricated_and_duplicate_quotes(self):
        sources=[{'evidence_id':'a','excerpt':'An exact public excerpt'},{'evidence_id':'b','excerpt':'A separate public excerpt'}]
        for raw in ('{"assessments":[],"limitations":"x","limitations":"y"}',json.dumps({'assessments':[{'evidence_id':'a','stance':'supports','quote':'Fabricated excerpt','rationale':'x'}]*2,'limitations':'x'})):
            with self.assertRaises(DomainError):parse_comparison(raw,sources)
    def test_learning_lineage_and_revocation(self):
        old=self.record('strategy_opportunity',{'supersedes':None});new=self.record('strategy_opportunity',{'supersedes':old});other=self.record('strategy_opportunity',{'supersedes':None})
        for oid in (old,other):
            plan=self.record('lab_plan',{'opportunity_id':oid,'hypothesis':'Test','metric':'calls','unit':'count','threshold':5,'direction':'at_least'})
            eid=self.store.add_evidence('owner','fixture','Outcome measurement');rid=self.accept(eid)
            self.record('lab_result',{'experiment_id':plan,'evidence_id':eid,'review_id':rid,'observed':3,'threshold_met':False,'limitations':'fixture'})
        report=learning_context(self.store,new);self.assertEqual(len(report['outcomes']),1);self.assertTrue(report['outcomes'][0]['prior_revision']);self.assertFalse(report['outcomes'][0]['threshold_met'])
        Reviewers(self.store).revoke(self.reviewer['reviewer_id']);self.assertEqual(learning_context(self.store,new)['stale_outcomes'],1)
        with self.assertRaises(DomainError):learning_context(self.store,old)
    def test_period_leap_and_year_boundary(self):
        self.assertEqual(period('2024-01-01',2),('2024-02-01','2024-02-29'));self.assertEqual(period('2024-12-01',2),('2025-01-01','2025-01-31'))
        for start,m in [('2024-01-02',1),('2024-01-01',True),('2024-01-01',37)]:
            with self.assertRaises(DomainError):period(start,m)
    def test_cash_not_profit_and_startup_once(self):
        values={'monthly_units':10,'price_paise':1000,'variable_cost_paise':200,'monthly_fixed_paise':1000,'startup_paise':2000,'opening_cash_paise':100000}
        rows=[{'direction':'inflow','paise':9000},{'direction':'outflow','paise':4000}]
        first=cash_variance(values,1,rows);second=cash_variance(values,2,rows)
        self.assertEqual(first['projected_net_movement_paise'],5000);self.assertEqual(first['net_movement_variance_paise'],0);self.assertEqual(second['net_movement_variance_paise'],-2000)

if __name__=='__main__':unittest.main()
