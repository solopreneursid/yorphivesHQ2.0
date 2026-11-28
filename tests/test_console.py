import base64
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from hq.core import Store
from hq.security import enroll_owner, rotate_owner
from hq.console import make_server
from hq.strategy import Strategy,DIMENSIONS

class ConsoleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'hq.sqlite3'
        with Store(self.path,create=True) as s:
            self.token=enroll_owner(s)['owner_credential']
            Strategy(s).propose(title='<script>alert(1)</script>',customer='fixture',problem='fixture',approach='fixture',counterargument='fixture',validation='fixture',dimensions=dict.fromkeys(DIMENSIONS,[]))
        self.path.chmod(0o600)
        self.server=make_server(self.path,0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.stop)
    def stop(self):
        self.server.shutdown();self.server.server_close();self.thread.join(3)
    def request(self,path='/',token=None,method='GET',headers=None):
        h=dict(headers or {})
        if token is not None: h['Authorization']='Basic '+base64.b64encode(('owner:'+token).encode()).decode()
        c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        try:
            c.request(method,path,headers=h); r=c.getresponse();return r.status,dict(r.getheaders()),r.read().decode()
        finally: c.close()
    def test_auth_and_live_counts(self):
        self.assertEqual(self.request()[0],401)
        self.assertEqual(self.request(token='wrong')[0],401)
        code,h,b=self.request('/api/status',self.token)
        self.assertEqual(code,200); self.assertEqual(h['Cache-Control'],'no-store')
        data=json.loads(b);self.assertEqual(len(data['opportunities']),1);self.assertEqual(data['evidence_count'],0);self.assertNotIn(self.token,b)
        with Store(self.path) as s: s.add_evidence('collector','fixture','test')
        self.assertEqual(json.loads(self.request('/api/status',self.token)[2])['evidence_count'],1)
    def test_html_escape(self):
        code,h,b=self.request(token=self.token);self.assertEqual(code,200);self.assertIn('&lt;script&gt;',b);self.assertNotIn('<script>',b)
    def test_host_origin_and_write_block(self):
        self.assertEqual(self.request(token=self.token,headers={'Host':'attacker.example'})[0],403)
        self.assertEqual(self.request(token=self.token,headers={'Origin':'https://attacker.example'})[0],403)
        self.assertEqual(self.request(token=self.token,headers={'Sec-Fetch-Site':'cross-site'})[0],403)
        self.assertEqual(self.request(token=self.token,method='POST')[0],405)
        self.assertEqual(self.request('/api/secret',self.token)[0],404)
    def test_rotated_credential(self):
        with Store(self.path) as s: new=rotate_owner(s,self.token)['owner_credential']
        self.assertEqual(self.request(token=self.token)[0],401)
        self.assertEqual(self.request(token=new)[0],200)
