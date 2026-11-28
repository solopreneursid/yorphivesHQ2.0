import tempfile
import unittest
from pathlib import Path
from hq.core import Store,DomainError
from hq.security import Reviewers
from hq.research import Research
from hq.corroboration import Corroboration

class CorroborationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.s=Store(Path(self.tmp.name)/'db',create=True);self.addCleanup(self.s.db.close)
        self.c=Corroboration(self.s);self.r=Reviewers(self.s);self.a=self.r.enroll('one');self.b=self.r.enroll('two');self.cid=self.c.register('Synthetic claim')
    def evidence(self,host,body,reviewer):
        sid=Research(self.s).register('owner','https://'+host+'/','test')['source_id']
        with self.s.transaction():
            eid=self.s.append('evidence','fixture',{'source':'https://'+host+'/','origin':'public_https_excerpt','source_id':sid,'body_sha256':body,'observation':'fixture'})
        self.r.review(reviewer['reviewer_id'],reviewer['reviewer_credential'],eid,'accepted','fixture')
        return eid,sid
    def attest(self,eid,reviewer,stance='supports',publisher='publisher'):
        self.c.attest(self.cid,eid,reviewer['reviewer_id'],reviewer['reviewer_credential'],stance,publisher,'fixture')
    def test_distinct_sources(self):
        e,_=self.evidence('one.example','a'*64,self.a);f,sid=self.evidence('two.example','b'*64,self.b)
        self.attest(e,self.a,publisher='first');self.attest(f,self.b,publisher='second')
        r=self.c.list()[0];self.assertEqual(r['state'],'multiple_source_support_attested');self.assertFalse(r['independent_corroboration_verified'])
        Research(self.s).disable('owner',sid);self.assertEqual(self.c.list()[0]['state'],'reassessment_required')
    def test_duplicate_body(self):
        e,_=self.evidence('one.example','a'*64,self.a);f,_=self.evidence('two.example','a'*64,self.b)
        self.attest(e,self.a,publisher='first');self.attest(f,self.b,publisher='second');self.assertEqual(self.c.list()[0]['state'],'insufficient_corroboration')
    def test_conflict(self):
        e,_=self.evidence('one.example','a'*64,self.a);f,_=self.evidence('two.example','b'*64,self.b)
        self.attest(e,self.a,publisher='first');self.attest(f,self.b,'contradicts','second');self.assertEqual(self.c.list()[0]['state'],'contradictory_attestations')
    def test_operator_evidence_denied(self):
        eid=self.s.add_evidence('fixture','operator','test')
        with self.assertRaises(DomainError):self.attest(eid,self.a)
