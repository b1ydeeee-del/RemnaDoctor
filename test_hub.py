import hashlib
import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import pair
from doctor import Monitor
from hub import Hub


class HubTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        mock = patch('doctor.ROOT', self.root)
        mock.start()
        self.addCleanup(mock.stop)
        self.cfg = dict(PANEL_URL='https://old.example', PANEL_TOKEN='old')
        self.hub = self.open()
        self.panel = dict(name='New', action='panel', url='https://new.example', token='privateToken')
        self.pid = self.hub.configure('default', self.panel)['panel']

    def open(self):
        hub = Hub(self.cfg, self.root/'data', Monitor)
        self.addCleanup(hub.db.close)
        return hub

    def invite(self):
        return self.hub.configure(self.pid, dict(name='Node', action='invite'))['code']

    def test_persistence(self):
        restored = self.open()
        self.assertEqual(restored.secret, self.hub.secret)
        self.assertEqual(restored.view('default')[0].cfg['PANEL_TOKEN'], 'old')
        monitor, names = restored.view(self.pid)
        self.assertEqual(monitor.cfg['PANEL_TOKEN'], 'privateToken')
        self.assertNotIn('privateToken', json.dumps(names))
        self.assertEqual((self.root/'data/admin.key').stat().st_mode & 0o077, 0)
        self.assertRaises(ValueError, restored.configure, self.pid, self.panel | dict(name='Other', url='http://a'))

    def test_pair_once_and_revoke(self):
        code = self.invite()
        key = secrets.token_hex(32)
        h = hashlib.sha256(key.encode()).hexdigest()
        self.assertEqual(self.hub.enroll(code, h), 204)
        self.assertEqual(self.hub.enroll(code, h), 401)
        header = 'Bearer ' + key
        restored = self.open()
        registry, name = restored.authenticate(header)
        self.assertEqual(name, 'Node')
        self.assertIs(registry, restored.view(self.pid)[0].registry)
        self.assertIsNone(restored.view('default')[0].registry.authenticate(header))
        restored.configure(self.pid, dict(action='revoke', name=name))
        self.assertIsNone(restored.authenticate(header))

    def test_expiry(self):
        with patch('hub.time.monotonic', return_value=0):
            code = self.invite()
        with patch('hub.time.monotonic', return_value=601):
            self.assertEqual(self.hub.enroll(code, 'f'*64), 401)

    def test_migration(self):
        old = Monitor(self.cfg)
        old.tracker.apply(dict(nodes=None, error='dns', agents=[]), self.cfg, 1000)
        self.assertEqual(self.open().view('default')[0].tracker.active['panel']['start'], 1000)

    def test_series(self):
        now = 300*10000
        with patch('hub.time.time', return_value=now):
            for t, v in [(0, 7), (now-600, 25), (now, 75)]:
                self.hub.record(self.pid, dict(demo=False, resources=dict(cpu=v,ram=30,disk=40), agents=[]), t)
            restored = self.open()
            self.assertEqual(restored.db.execute('select count(*) from points').fetchone()[0], 2)
            points = restored.series(self.pid, '', 1)
            self.assertEqual(len(points), 288)
            self.assertEqual(points[-2][1], None)
            self.assertEqual(restored.series(self.pid, '', 7)[-1][1], 50)
            self.assertEqual(restored.series('default', '', 30)[-1][1], None)
            restored.configure(self.pid, dict(action='remove'))
            self.assertNotIn(self.pid, self.open().names)

    def test_pair_client(self):
        path = self.root / 'agent.env'
        with patch('agent.http.client.HTTPSConnection') as conn:
            client = conn.return_value
            client.getresponse.return_value.status = 401
            self.assertRaises(ValueError, pair, 'https://receiver.example', self.invite(), path)
            self.assertFalse(path.exists())
            client.getresponse.return_value.status = 204
            code = self.invite()
            pair('https://receiver.example', code, path)
            token = path.read_text().split('AGENT_TOKEN=')[1].splitlines()[0]
            self.assertNotIn(token, str(client.request.call_args))
            self.assertEqual(self.hub.enroll(code, client.request.call_args.args[3]['X-Agent-Digest']), 204)
            self.assertIsNotNone(self.hub.authenticate('Bearer ' + token))
            self.assertRaises(FileExistsError, pair, 'https://receiver.example', code, path)
