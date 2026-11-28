import hashlib
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from hq.core import Store, DomainError
from hq.research import Research, validate_url, public_addresses, fetch, fetch_bounded, MAX_BYTES, MIN_INTERVAL, DAILY_FETCHES
from hq.security import Reviewers, enroll_owner, rotate_owner, enroll_recovery, recover_owner, owner_gate


def fixture(body='a public observation'):
    return {'state':'collected','status':200,'bytes':len(body.encode()),'sha256':hashlib.sha256(body.encode()).hexdigest(),
            'excerpt':body,'media_type':'text/plain','etag':'"v1"','modified':None}


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.store = Store(Path(self.temp.name)/'hq.db',create=True); self.research = Research(self.store)
    def tearDown(self): self.store.db.close(); self.temp.cleanup()
    def enroll(self, suffix='a'): return self.research.register('owner', 'https://example.com/'+suffix, 'public market evidence')['source_id']
    def test_url_scope(self):
        for url in ('http://example.com','https://localhost','https://127.0.0.1','https://[::1]','https://example.com:444/','https://a:b@example.com','https://example.com/?q=a','https://example.com/#a','https://example.com/\nX: y','https://example.com\\@other.com'):
            with self.subTest(url=url), self.assertRaises(DomainError): validate_url(url)
        self.assertEqual(validate_url('https://EXAMPLE.COM:443/a'),'https://example.com/a')
    def test_dns_private_mixed_answers(self):
        for ip in ('127.0.0.1','10.1.2.3','169.254.169.254','192.168.1.1','100.64.0.1','224.1.1.1','0.0.0.0'):
            with self.subTest(ip=ip), patch('hq.research.socket.getaddrinfo',return_value=[(socket.AF_INET,1,6,'',('8.8.8.8',443)),(socket.AF_INET,1,6,'',(ip,443))]), self.assertRaises(DomainError): public_addresses('example.com')
        with patch('hq.research.socket.getaddrinfo',return_value=[(socket.AF_INET,1,6,'',('8.8.8.8',443))]): self.assertEqual(public_addresses('example.com'),[(socket.AF_INET,('8.8.8.8',443))])
    def test_fetch_pinned_connection(self):
        from hq.research import PinnedHTTPS
        conn = PinnedHTTPS('example.com',timeout=5); context=MagicMock(); conn._context=context
        with patch('hq.research.public_addresses',return_value=[(socket.AF_INET,('8.8.8.8',443))]), patch('hq.research.socket.socket') as sock:
            conn.connect(); sock.return_value.connect.assert_called_once_with(('8.8.8.8',443)); context.wrap_socket.assert_called_once_with(sock.return_value,server_hostname='example.com')
    def test_response_limits_and_redirect(self):
        with patch('hq.research.PinnedHTTPS') as cls:
            conn=cls.return_value; response=conn.getresponse.return_value
            response.getheader.side_effect=lambda name, default=None: {'Content-Type':'text/plain','Content-Encoding':'identity'}.get(name,default)
            response.status=302
            with self.assertRaisesRegex(DomainError,'redirects'): fetch('https://example.com/')
            response.status=200; response.read.return_value=b'x'*(MAX_BYTES+1)
            with self.assertRaisesRegex(DomainError,'byte limit'): fetch('https://example.com/')
            response.read.return_value=b'public text'; self.assertEqual(fetch('https://example.com/')['excerpt'],'public text')
            response.status=304; self.assertEqual(fetch('https://example.com/',etag='"x"')['state'],'unchanged')
            self.assertEqual(conn.request.call_args.kwargs['headers']['If-None-Match'],'"x"')
    def test_real_child_rejects_ip_without_network(self):
        with self.assertRaisesRegex(DomainError,'fetch failed'): fetch_bounded('https://127.0.0.1/',None,None)
    def test_collection_provenance_and_review(self):
        sid=self.enroll()
        with patch('hq.research.fetch_bounded',return_value=fixture()): result=self.research.collect('owner',sid)
        evidence=self.store.state()[0][result['evidence_id']]
        self.assertEqual(evidence['body_sha256'],fixture()['sha256']); self.assertEqual(evidence['verification'],'unreviewed')
        with self.assertRaisesRegex(DomainError,'authenticated'): self.store.review('fake',result['evidence_id'],'accepted','claim')
        with self.assertRaisesRegex(DomainError,'accepted'): self.store.recommend('owner','title','thesis','counter',[result['evidence_id']])
        with self.assertRaisesRegex(DomainError,'cooldown'): self.research.collect('owner',sid)
    def test_dedup_conditional_and_disable(self):
        sid=self.enroll()
        with patch('hq.research.now_seconds',return_value=100000),patch('hq.research.fetch_bounded',return_value=fixture()): self.research.collect('owner',sid)
        with patch('hq.research.now_seconds',return_value=100000+MIN_INTERVAL),patch('hq.research.fetch_bounded',return_value=fixture()) as f:
            self.assertEqual(self.research.collect('owner',sid)['state'],'duplicate'); self.assertEqual(f.call_args.args[1],'"v1"')
        self.assertEqual(len(self.store.state()[0]),1)
        self.research.disable('owner',sid)
        with self.assertRaisesRegex(DomainError,'disabled'): self.research.collect('owner',sid)
    def test_failures_count_and_daily_limit(self):
        for i in range(DAILY_FETCHES):
            with patch('hq.research.fetch_bounded',side_effect=TimeoutError): self.assertEqual(self.research.collect('owner',self.enroll(str(i)))['state'],'failed')
        self.assertEqual(self.research.status()['attempts_reserved_24h'],DAILY_FETCHES)
        with self.assertRaisesRegex(DomainError,'budget'): self.research.collect('owner',self.enroll('last'))
    def test_disable_in_flight_discards(self):
        sid=self.enroll()
        def disable(*_): self.research.disable('owner',sid); return fixture()
        with patch('hq.research.fetch_bounded',side_effect=disable): self.assertEqual(self.research.collect('owner',sid)['state'],'discarded')
        self.assertFalse(self.store.state()[0])

class AuthTests(unittest.TestCase):
    def setUp(self): self.temp=tempfile.TemporaryDirectory(); self.store=Store(Path(self.temp.name)/'hq.db',create=True)
    def tearDown(self): self.store.db.close(); self.temp.cleanup()
    def test_owner_rotation_recovery(self):
        old=enroll_owner(self.store)['owner_credential']; rec=enroll_recovery(self.store,old)['recovery_credential']
        new=rotate_owner(self.store,old)['owner_credential']
        with self.assertRaises(DomainError): rotate_owner(self.store,old)
        with self.assertRaises(DomainError): recover_owner(self.store,rec)
        rec=enroll_recovery(self.store,new)['recovery_credential']; final=recover_owner(self.store,rec)['owner_credential']
        with self.assertRaises(DomainError): recover_owner(self.store,rec)
        with self.assertRaises(DomainError): rotate_owner(self.store,new)
        with patch('sys.stdin.isatty',return_value=False),patch('sys.stdin.readline',return_value=final+'\n'): owner_gate(self.store,'status')
        for secret in (old,new,final,rec): self.assertNotIn(secret,str(self.store.rows()))
    def test_authenticated_review_and_revocation(self):
        eid=self.store.add_evidence('contributor','public','claim'); reviewers=Reviewers(self.store); r=reviewers.enroll('reviewer name')
        rid,token=r['reviewer_id'],r['reviewer_credential']
        with self.assertRaises(DomainError): reviewers.review(rid,'bad',eid,'accepted','rationale')
        with self.assertRaises(DomainError): self.store.review(rid,eid,'accepted','fake')
        reviewers.review(rid,token,eid,'accepted','rationale'); self.assertEqual(self.store.state()[1][eid]['assurance'],'authenticated_reviewer_attestation')
        with self.assertRaises(DomainError): self.store.review('other',eid,'rejected','fake')
        reviewers.revoke(rid)
        with self.assertRaises(DomainError): reviewers.review(rid,token,eid,'rejected','reason')
        self.assertNotIn(token,str(self.store.rows()))
    def test_self_review(self):
        eid=self.store.add_evidence('contributor','public','claim'); r=Reviewers(self.store).enroll('Contributor')
        with self.assertRaisesRegex(DomainError,'self review'): Reviewers(self.store).review(r['reviewer_id'],r['reviewer_credential'],eid,'accepted','reason')
    def test_review_broker_narrow_scope_and_daily_limit(self):
        import json
        from hq.broker import request
        eid=self.store.add_evidence('contributor','public','claim'); r=Reviewers(self.store).enroll('reviewer name')
        obj={'action':'review','reviewer_id':r['reviewer_id'],'credential':r['reviewer_credential'],'evidence_id':eid,'verdict':'accepted','rationale':'assessment'}
        self.assertFalse(request(self.store,json.dumps({**obj,'actor':'owner'}).encode())['ok'])
        self.assertFalse(request(self.store,json.dumps({**obj,'credential':'invalid'}).encode())['ok'])
        for _ in range(24): self.assertTrue(request(self.store,json.dumps(obj).encode())['ok'])
        self.assertFalse(request(self.store,json.dumps(obj).encode())['ok'])
