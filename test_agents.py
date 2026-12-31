from pathlib import Path
import hashlib
import http.client
import json
import os
import secrets
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from agent import endpoint, send
from doctor import Monitor, inspect
from receiver import Intake, Registry, serve
from tracking import Tracker

TOKEN = secrets.token_hex(32)
KEY = hashlib.sha256(TOKEN.encode()).hexdigest()
CFG = {'AGENT_KEYS': 'London=' + KEY}
SAMPLE = dict(cpu=0, ram=29, disk=50)


class Agents(unittest.TestCase):
    def test_isolation(self):
        second = secrets.token_hex(32)
        reg = Registry(dict(AGENT_KEYS=CFG['AGENT_KEYS']+';Rome='+hashlib.sha256(second.encode()).hexdigest()))
        self.assertEqual(reg.authenticate('Bearer '+second), 'Rome')
        self.assertEqual(reg.authenticate('Bearer '+TOKEN), 'London')
        self.assertIsNone(reg.authenticate('Bearer '+KEY))
        self.assertIsNone(serve(Registry({}), '127.0.0.1'))
        self.assertTrue(inspect(CFG)['standalone'])
        self.assertRaises(ValueError, Registry, dict(AGENT_KEYS=CFG['AGENT_KEYS']+';Rome='+KEY))

    def test_freshness_and_recovery(self):
        reg = Registry(CFG)
        with tempfile.TemporaryDirectory() as tmp:
            tracker = Tracker(CFG, tmp)
            def tick(offset):
                now = reg.start + offset
                result = dict(nodes=None, error='dns', agents=reg.snapshot(now))
                tracker.apply(result, CFG, now)
                return result
            self.assertEqual(tick(1)['agents'][0]['state'], 'wait')
            with patch('receiver.time.time', return_value=reg.start+10):
                self.assertEqual(reg.accept('London', SAMPLE), 204)
                self.assertEqual(reg.accept('London', SAMPLE), 429)
            self.assertEqual(tick(129)['agents'][0]['state'], 'ok')
            stale = tick(130)
            self.assertEqual(stale['agents'][0]['state'], 'bad')
            self.assertEqual(len(stale['events']), 2)
            with patch('receiver.time.time', return_value=reg.start+135):
                reg.accept('London', SAMPLE)
            result = tick(140)
            self.assertEqual(len(tracker.active), 1)
            self.assertEqual(result['events'][-1]['end'], reg.start+140)

    def test_standalone(self):
        with tempfile.TemporaryDirectory() as tmp, patch('doctor.ROOT', Path(tmp)):
            monitor = Monitor(CFG)
            monitor.registry.accept('London', SAMPLE)
            monitor.check()
            self.assertFalse(monitor.snapshot['demo'])
            self.assertEqual(monitor.snapshot['events'], [])
            self.assertNotIn(KEY, json.dumps(monitor.snapshot))

    def test_validation(self):
        for url in ('http://example.org', 'https://x@y', 'https://example.org/status',
                    'https://example.org?a=b'):
            self.assertRaises(ValueError, endpoint, url)
        for bad in ([], {}, dict(SAMPLE, ram=True), dict(SAMPLE, cpu=-1),
                    dict(SAMPLE, name='fake'), dict(SAMPLE, disk=105)):
            self.assertEqual(Registry(CFG).accept('London', bad), 400)

    @unittest.skipUnless(shutil.which('openssl'), 'requires openssl')
    def test_https(self):
        with tempfile.TemporaryDirectory() as tmp:
            key, cert = tmp+'/key', tmp+'/cert'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes',
                            '-days','1','-keyout',key,'-out',cert,'-subj','/CN=localhost',
                            '-addext','subjectAltName=IP:127.0.0.1'], check=True, capture_output=True)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, key)
            with ThreadingHTTPServer(('127.0.0.1', 0), Intake) as server:
                server.registry = Registry(CFG)
                server.socket = ctx.wrap_socket(server.socket, server_side=True)
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    url = f'https://127.0.0.1:{server.server_port}'
                    self.assertRaises(ssl.SSLError, send, url, TOKEN, SAMPLE)
                    with patch.dict(os.environ, SSL_CERT_FILE=cert):
                        self.assertEqual(send(url, KEY, SAMPLE), 401)
                        self.assertEqual(send(url, TOKEN, {'text': 'a'*600}), 413)
                        self.assertEqual(send(url, TOKEN, dict(SAMPLE, shell='test')), 400)
                        self.assertEqual(send(url, TOKEN, SAMPLE), 204)
                        client = http.client.HTTPSConnection('127.0.0.1', server.server_port)
                        client.request('GET', '/status')
                        self.assertEqual(client.getresponse().status, 501)
                        client.close()
                finally:
                    server.shutdown()
