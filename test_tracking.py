import tempfile
import unittest
from unittest.mock import patch

from doctor import nodes, Monitor
from tracking import Tracker, deliver

NODE = dict(name='Node', uuid='id1', isConnected=True, isDisabled=False,
            isConnecting=False, address='private.example', port=2345)
CFG = dict(PANEL_URL='https://private.example', TG_BOT_TOKEN='123:test_token', TG_CHAT_ID='77')


class Timeline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = tmp.name
        self.tracker = Tracker(CFG, self.directory)
        mock = patch('tracking.http.client.HTTPSConnection')
        self.http = mock.start()
        self.addCleanup(mock.stop)
        self.client = self.http.return_value
        self.client.getresponse.return_value.status = 200
        self.client.getresponse.return_value.read.return_value = b'{"ok": true}'

    def sample(self, now, items, **extra):
        r = dict(nodes=nodes(items) if items is not None else None, **extra)
        self.tracker.apply(r, CFG, now)
        self.assertNotIn('_meta', str(r))
        return r

    def test_outage_restart_recovery(self):
        down = NODE | dict(isConnected=False, lastStatusMessage='secret ECONNREFUSED')
        self.sample(0, [NODE])
        self.sample(10, [down])
        self.tracker = Tracker(CFG, self.directory)
        r = self.sample(70, [down])
        self.assertEqual(self.client.request.call_count, 1)
        self.assertEqual(r['events'][0]['start'], 10)
        self.assertIn('Отказ', r['events'][0]['reason'])
        self.assertNotIn('secret', str(self.client.request.call_args))
        for value in ('secret', 'private.example', 'test_token'):
            self.assertNotIn(value, self.tracker.path.read_text())
        self.sample(85, [down | dict(isConnecting=True)])
        r = self.sample(100, [NODE])
        self.assertEqual(r['events'][0]['end'], 100)
        self.assertEqual(self.client.request.call_count, 2)

    def test_panel_outage_preserves_node(self):
        self.sample(1, [NODE, NODE | dict(uuid='2', isConnected=False)])
        r = self.sample(5, None, api=503)
        self.assertEqual(len(r['events']), 2)
        self.assertEqual(len(self.tracker.previous), 2)
        self.sample(6, None, error='dns')
        self.assertEqual(self.client.request.call_count, 2)
        r = self.sample(9, [NODE, NODE | dict(uuid='2', isConnected=False)])
        self.assertEqual(sum(e['end'] is None for e in r['events']), 1)

    def test_disabled_and_removed(self):
        down = NODE | dict(isConnected=False)
        self.sample(1, [down])
        r = self.sample(2, [down | dict(isDisabled=True)])
        self.assertEqual(r['events'][0]['outcome'], 'Отключена')
        self.sample(3, [down])
        self.assertEqual(self.sample(4, [])['events'][0]['outcome'], 'Нет в списке')

    def test_changes_bounded(self):
        for i in range(204):
            r = self.sample(i, [NODE | dict(port=3000+i)])
        self.assertEqual(len(r['events']), 200)
        self.assertIn('порт', r['events'][0]['reason'])
        self.client.request.assert_not_called()

    def test_counter_reset(self):
        def read(t, used):
            n = NODE | dict(isTrafficTrackingActive=True, trafficUsedBytes=used, trafficLimitBytes=500)
            return self.sample(t, [n])['nodes'][0]['traffic']['eta']
        self.assertIsNone(read(0, 100))
        self.assertIsNone(read(300, 150))
        self.assertEqual(read(3600, 200), 10800)
        self.assertIsNone(read(3700, 10))
        self.assertEqual(read(3800, 510), 0)

    def test_demo_never_contacts_telegram(self):
        m = Monitor(dict(TG_BOT_TOKEN='123:test', TG_CHAT_ID='1'))
        m.check()
        self.http.assert_not_called()

    def test_telegram_failure(self):
        self.client.request.side_effect = TimeoutError
        self.assertEqual(deliver(CFG, ['event']), 'failed')
        self.assertEqual(deliver({}, ['event']), 'off')

    def test_corrupt_storage(self):
        self.tracker.path.write_text('{')
        self.tracker = Tracker(CFG, self.directory)
        self.assertFalse(self.sample(1, [NODE])['storage'])
        self.assertEqual(self.tracker.path.read_text(), '{')
