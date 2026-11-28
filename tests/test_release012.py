import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hq.core import Store, DomainError
from hq.security import Reviewers
from hq.semantic import Semantic, parse_draft
from hq.mind import Mind, digest
from hq.benchmark import SUITE_VERSION, CASES
from hq.flow import Flow, now_seconds
from hq.coordination import plan
from hq.evolution import Evolution
from hq.candidate import compare
from hq.effectiveness import effectiveness
from hq.strategy import Strategy, DIMENSIONS
from hq.lab import Lab

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.s=Store(self.root/'db',create=True);self.addCleanup(self.s.db.close)
        self.r=Reviewers(self.s);self.rev=self.r.enroll('fixture reviewer')
        self.eid=self.s.add_evidence('fixture','fixture','Customers reported difficulty finding service appointments.')
        self.review(self.eid)
        self.draft={'quote':'difficulty finding service appointments','customer':'potential customers','problem':'appointment discovery','hypothesis':'test an appointment directory','counterargument':'incumbents may already serve them','validation':'interview users'}
    def review(self,eid,verdict='accepted'):
        return self.r.review(self.rev['reviewer_id'],self.rev['reviewer_credential'],eid,verdict,'fixture')
    def local_model(self,age=0):
        runner=self.root/'runner';weights=self.root/'weights';runner.write_bytes(b'fixture');runner.chmod(0o700);weights.write_bytes(b'fixture')
        spec=Mind(self.s).register('fixture','local-test',runner,weights,'fixture')
        with self.s.transaction():
            self.s.append('model_qualification','fixture',{'suite':SUITE_VERSION,'suite_sha256':digest(CASES),'model_id':'local-test','model_spec_sha256':digest(spec),'completed':True,'passed':len(CASES),'total':len(CASES),'measured_at':now_seconds()-age})
    def run_record(self):
        return {'state':'succeeded','assurance':'unverified_model_draft','output':json.dumps(self.draft),'run_id':'fixture-run'}
    def test_no_deterministic_semantics(self):
        with self.assertRaises(DomainError): Semantic(self.s).generate(self.eid,'memory-summary')
    def test_bad_quote_and_duplicate_keys(self):
        with self.assertRaises(DomainError): parse_draft(json.dumps(self.draft),'unrelated')
        with self.assertRaises(DomainError): parse_draft('{"quote":"a","quote":"b"}','a')
    def test_draft_and_dedupe(self):
        self.local_model()
        with patch('hq.semantic.Mind.infer',return_value=self.run_record()):
            a=Semantic(self.s).generate(self.eid,'local-test');b=Semantic(self.s).generate(self.eid,'local-test')
        self.assertTrue(a['created']);self.assertFalse(b['created']);self.assertEqual(a['draft_id'],b['draft_id']);self.assertEqual(Semantic(self.s).list()[0]['authorization'],'none');self.assertEqual(Strategy(self.s).list(),[])
        self.review(self.eid,'rejected');self.assertEqual(Semantic(self.s).list()[0]['state'],'reassessment_required')
    def test_stale_qualification(self):
        self.local_model(age=8*86400)
        with self.assertRaises(DomainError): Semantic(self.s).generate(self.eid,'local-test')
    def test_revocation_during_inference(self):
        self.local_model()
        def infer(*_):self.r.revoke(self.rev['reviewer_id']);return self.run_record()
        with patch('hq.semantic.Mind.infer',side_effect=infer):
            with self.assertRaises(DomainError):Semantic(self.s).generate(self.eid,'local-test')
        self.assertEqual(Semantic(self.s).list(),[])
    def candidate(self):
        base=self.root/'base';new=self.root/'new';base.write_bytes(b'base');new.write_bytes(b'new')
        cid=Evolution(self.s).propose('core','fixture','fixture','fixture',base,new);return cid,base,new
    def test_sandbox_fails_closed(self):
        args=self.candidate()
        with patch('hq.candidate.prerequisites',return_value=False),patch('hq.candidate.run_fixture') as run:
            with self.assertRaises(DomainError):compare(self.s,*args,'input','output')
            run.assert_not_called()
    def test_measurement_records_and_budget(self):
        args=self.candidate();a={'fixture_passed':True,'cpu_ms':10,'peak_kib':100};b={'fixture_passed':True,'cpu_ms':11,'peak_kib':99}
        with patch('hq.candidate.prerequisites',return_value=True),patch('hq.candidate.run_fixture',side_effect=[a,b]*4):
            for _ in range(4):
                r=compare(self.s,*args,'input','output');self.assertTrue(r['cpu_regression']);self.assertFalse(r['promotion_authorized'])
            with self.assertRaises(DomainError):compare(self.s,*args,'input','output')
    def test_artifact_changed(self):
        args=self.candidate();args[2].write_bytes(b'changed')
        with patch('hq.candidate.prerequisites',return_value=True),patch('hq.candidate.run_fixture') as run:
            with self.assertRaises(DomainError):compare(self.s,*args,'input','output')
            run.assert_not_called()
    def test_backlog_rotation(self):
        for i in range(40):self.s.add_evidence('fixture','fixture',str(i))
        before=plan(self.s); self.assertEqual(before,plan(self.s))
        Flow(self.s).enqueue('owner','intelligence_review','one');Flow(self.s).run()
        after=plan(self.s);self.assertEqual(after['evidence_cursor'],before['next_evidence_cursor']);self.assertLess(after['counts']['evidence_review'],32)
        Flow(self.s).enqueue('owner','intelligence_review','two');Flow(self.s).run();self.assertEqual(plan(self.s)['evidence_cursor'],0)
    def test_outcome_reassessment(self):
        oid=Strategy(self.s).propose(title='fixture',customer='fixture',problem='fixture',approach='fixture',counterargument='fixture',validation='fixture',dimensions={d:[self.eid] for d in DIMENSIONS})
        eid=Lab(self.s).plan(oid,'fixture','count','units','at_least',5,'fixture')
        obs=self.s.add_evidence('fixture','fixture','observed 6');self.review(obs);Lab(self.s).result(eid,6,obs,'fixture')
        self.assertEqual(effectiveness(self.s)['threshold_met'],1);self.review(obs,'rejected');r=effectiveness(self.s);self.assertEqual(r['threshold_met'],0);self.assertEqual(r['reassessment_required'],1);self.assertFalse(r['commercial_success_verified'])
    def test_archive_retention_non_destructive(self):
        from hq.archive import archive
        from hq.retention import retention_plan
        root=self.root/'archives';root.mkdir(mode=0o700)
        for i in range(3):
            self.s.add_evidence('fixture','fixture',str(i));archive(self.s,root/str(i))
        plan=retention_plan(root,keep=2);self.assertEqual(plan['retain'],['2','1']);self.assertEqual(plan['review_for_offline_retention'],['0']);self.assertFalse(plan['deletion_authorized']);self.assertEqual(len(list(root.iterdir())),3)
        (root/'0'/'manifest.json').write_text('{}');plan=retention_plan(root,keep=2);self.assertEqual(plan['review_for_offline_retention'],[]);self.assertEqual(len(plan['invalid_archives']),1)
    def test_preview_payload_no_bindings(self):
        from preview.deploy import payload
        data,ctype=payload(b'export default {}');self.assertIn(b'"bindings": []',data);self.assertIn(b'export default {}',data);self.assertIn('multipart/form-data',ctype)
    def test_preview_http_verification(self):
        from preview.deploy import verify_preview
        with patch('preview.deploy.request',return_value=b'v0.12.0 Preview only. No private business data'):
            verify_preview('https://example.invalid','0.12.0')
        with patch('preview.deploy.request',return_value=b'v0.11.0 Preview only. No private business data'):
            with self.assertRaises(ValueError):verify_preview('https://example.invalid','0.12.0')
