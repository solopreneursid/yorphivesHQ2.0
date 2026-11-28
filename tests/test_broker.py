import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from hq.core import Store
from hq.agents import Workforce
from hq.broker import request, serve

class BrokerTests(unittest.TestCase):
    def test_envelope_and_scoped_authorization(self):
        with tempfile.TemporaryDirectory() as d, Store(Path(d)/'db',create=True) as s:
            w=Workforce(s).configure('owner','worker','summary',['memory_summary'])
            obj={'worker_id':w['worker_id'],'credential':w['credential'],'kind':'memory_summary','key':'one'}
            self.assertTrue(request(s,json.dumps(obj).encode())['ok'])
            self.assertFalse(request(s,json.dumps({**obj,'actor':'owner'}).encode())['ok'])
            self.assertFalse(request(s,json.dumps({**obj,'kind':'integrity_check'}).encode())['ok'])
            self.assertFalse(request(s,json.dumps({**obj,'credential':'bad'}).encode())['ok'])
            self.assertFalse(request(s,b'x'*4097)['ok'])
    def test_real_unix_socket(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'db'; path=Path(d)/'broker.sock'
            with Store(db,create=True) as s:
                w=Workforce(s).configure('owner','worker','summary',['memory_summary'])
            errors=[]
            def worker():
                try:
                    with Store(db) as s: serve(s,path,seconds=4,max_requests=1)
                except Exception as e: errors.append(e)
            t=threading.Thread(target=worker); t.start()
            try:
                for _ in range(100):
                    if path.exists(): break
                    time.sleep(.02)
                with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
                    c.settimeout(2); c.connect(str(path)); c.sendall((json.dumps({'worker_id':w['worker_id'],'credential':w['credential'],'kind':'memory_summary','key':'socket'})+'\n').encode()); self.assertTrue(json.loads(c.makefile('rb').readline())['ok'])
            finally: t.join(5)
            self.assertFalse(errors); self.assertFalse(path.exists())
    def test_reviewer_real_unix_socket(self):
        from hq.security import Reviewers
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'db'; path=Path(d)/'review.sock'
            with Store(db,create=True) as s:
                eid=s.add_evidence('source','local','evidence'); r=Reviewers(s).enroll('Reviewer')
            errors=[]
            def worker():
                try:
                    with Store(db) as s: serve(s,path,seconds=4,max_requests=1)
                except Exception as e: errors.append(e)
            t=threading.Thread(target=worker); t.start()
            try:
                for _ in range(100):
                    if path.exists(): break
                    time.sleep(.02)
                with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
                    c.settimeout(2); c.connect(str(path)); c.sendall((json.dumps({'action':'review','reviewer_id':r['reviewer_id'],'credential':r['reviewer_credential'],'evidence_id':eid,'verdict':'accepted','rationale':'reviewed'})+'\n').encode()); self.assertTrue(json.loads(c.makefile('rb').readline())['ok'])
            finally: t.join(5)
            self.assertFalse(errors); self.assertFalse(path.exists())
            with Store(db) as s: self.assertEqual(s.state()[1][eid]['assurance'],'authenticated_reviewer_attestation')
