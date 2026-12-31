import json
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from doctor import inspect, logs, nodes, Monitor

NODE = dict(name='Test', isConnected=True, isDisabled=False, isConnecting=False,
            usersOnline=4, address='private.example', lastStatusMessage='secret')


class Checks(unittest.TestCase):
    def test_states(self):
        for changes, expected in [({}, 'ok'), (dict(isConnected=False), 'bad'),
                                  (dict(isConnecting=True), 'wait'),
                                  (dict(isDisabled=True, isConnecting=True), 'off')]:
            result = nodes([NODE | changes])[0]
            self.assertEqual(result['state'], expected)
            self.assertNotIn('secret', str(result))
            self.assertNotIn('private.example', str(result))

    def test_unknown_format(self):
        for data in ({}, [None], [NODE | {'isConnected': 'false'}]):
            with self.assertRaises(ValueError):
                nodes(data)

    def test_config(self):
        for url in ('http://panel', '', 'https://x@y', 'https://panel?key=test'):
            self.assertEqual(inspect(dict(PANEL_URL=url, PANEL_TOKEN='test'))['error'], 'config')

    def test_demo(self):
        m = Monitor({})
        m.check()
        self.assertTrue(m.snapshot['demo'])
        self.assertEqual(len(m.history), 60)

    def test_log(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'log'
            self.assertIs(logs(p), False)
            p.write_text('oom-kill\n' + 'OK\n'*500 + 'x509 secret\nECONNREFUSED\n')
            result = logs(p)
            self.assertEqual((result['memory'], result['tls'], result['refused']), (0, 1, 1))
            self.assertNotIn('secret', str(result))


class Panel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != '/api/nodes':
            return self.send_error(404)
        key = self.headers.get('Authorization')
        if key == 'Bearer redirect':
            self.send_response(302)
            self.send_header('Location', '/elsewhere')
            self.end_headers()
            return
        if key not in ('Bearer valid', 'Bearer invalidJSON'):
            return self.send_error(401)
        self.send_response(200)
        self.end_headers()
        if key == 'Bearer valid':
            self.wfile.write(json.dumps({'response': [NODE]}).encode())


@unittest.skipUnless(shutil.which('openssl'), 'requires openssl')
class Integration(unittest.TestCase):
    def test_local_https(self):
        with tempfile.TemporaryDirectory() as d:
            key, cert = str(Path(d)/'key'), str(Path(d)/'cert')
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes',
                            '-days','30','-keyout',key,'-out',cert,'-subj','/CN=localhost',
                            '-addext','subjectAltName=IP:127.0.0.1'], check=True, capture_output=True)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, key)
            with HTTPServer(('127.0.0.1', 0), Panel) as server:
                server.socket = ctx.wrap_socket(server.socket, server_side=True)
                threading.Thread(target=server.serve_forever, daemon=True).start()
                try:
                    url = f'https://127.0.0.1:{server.server_port}/api/'
                    def check(token):
                        return inspect(dict(PANEL_URL=url, PANEL_TOKEN=token))
                    self.assertEqual(check('valid')['error'], 'tls')
                    with patch.dict(os.environ, SSL_CERT_FILE=cert):
                        result = check('valid')
                        self.assertEqual(result['nodes'][0]['users'], 4)
                        self.assertGreater(result['tls'], 27)
                        self.assertEqual(check('bad')['api'], 401)
                        self.assertEqual(check('redirect')['api'], 302)
                        self.assertEqual(check('invalidJSON')['error'], 'schema')
                finally:
                    server.shutdown()
