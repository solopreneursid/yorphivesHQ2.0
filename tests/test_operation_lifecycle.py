import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from hq.core import Store
from hq.flow import now_seconds,Flow
from hq.research import Research
from hq.security import Reviewers
from hq.operation import configure,tick

class OperationLifecycleTests(unittest.TestCase):
    def test_reviewed_source_to_draft_to_scheduled_action(self):
        with TemporaryDirectory() as tmp,Store(Path(tmp)/'hq.db',create=True) as store:
            url='https://example.com/report'
            sid=Research(store).register('owner',url,'fixture')['source_id']
            body='Public fixture excerpt describes a customer problem.'
            with store.transaction():
                eid=store.append('evidence','fixture',{'source':url,'source_id':sid,'observation':body,'origin':'public_https_excerpt','verification':'unreviewed','body_sha256':hashlib.sha256(body.encode()).hexdigest(),'body_bytes':len(body),'media_type':'text/plain','retrieved_at':now_seconds()})
            reviewer=Reviewers(store).enroll('fixture reviewer')
            Reviewers(store).review(reviewer['reviewer_id'],reviewer['reviewer_credential'],eid,'accepted','fixture')
            output=json.dumps({'quote':'Public fixture excerpt','customer':'fixture','problem':'fixture','hypothesis':'tentative fixture hypothesis','counterargument':'not verified','validation':'fixture only'})
            with patch('hq.operation._qualified_id',return_value='qualification'),patch('hq.semantic.qualified',return_value=True),patch('hq.coordination.qualified',return_value=True),patch('hq.semantic.Mind.infer',return_value={'state':'succeeded','assurance':'unverified_model_draft','run_id':'fixture-model-run','output':output}):
                configure(store,True,'fixture-model')
                result=tick(store)
                self.assertEqual(result['state'],'draft_recorded')
                Flow(store).enqueue('owner','intelligence_review','fixture-cycle')
                actions=Flow(store).run()[0]['output']['actions']
                self.assertIn(('review_semantic_hypothesis',result['draft_id']),[(x['kind'],x['record_id']) for x in actions])
                Reviewers(store).revoke(reviewer['reviewer_id'])
                Flow(store).enqueue('owner','intelligence_review','fixture-cycle-revoked')
                actions=Flow(store).run()[0]['output']['actions']
                self.assertIn(('reassess_semantic_hypothesis',result['draft_id']),[(x['kind'],x['record_id']) for x in actions])
            self.assertEqual(store.db.execute("SELECT count(*) FROM events WHERE kind='strategy_opportunity'").fetchone()[0],0)
