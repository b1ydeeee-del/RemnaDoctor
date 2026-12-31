"""Dedicated loopback metrics endpoint behind a TLS reverse proxy."""
import hashlib
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Registry:
    def __init__(self, cfg):
        self.keys = {}
        self.samples = {}
        self.joined = {}
        self.lock = threading.Lock()
        self.start = int(time.time())
        self.ttl = int(cfg.get('AGENT_TIMEOUT') or 120)
        if not 30 <= self.ttl <= 86400:
            raise ValueError('AGENT_TIMEOUT must be 30–86400')
        for pair in filter(None, cfg.get('AGENT_KEYS', '').split(';')):
            label, _, key = pair.partition('=')
            name = label.strip()
            if (not name or len(name) > 100 or not name.isprintable()
                    or not re.fullmatch('[0-9a-f]{64}', key)
                    or key in self.keys or name in self.keys.values()):
                raise ValueError('Expected unique name=sha256 pairs in AGENT_KEYS')
            self.keys[key] = name

    def authenticate(self, header):
        if not re.fullmatch('Bearer [a-f0-9]{64}', header):
            return None
        return self.keys.get(hashlib.sha256(header[7:].encode()).hexdigest())

    def accept(self, name, sample):
        if not isinstance(sample, dict) or set(sample) != {'cpu', 'ram', 'disk'}:
            return 400
        if all(v is None for v in sample.values()) or any(
                v is not None and (type(v) is not int or not 0 <= v <= 100)
                for v in sample.values()):
            return 400
        now = int(time.time())
        with self.lock:
            if name in self.samples and 0 <= now - self.samples[name]['seen'] < 5:
                return 429
            self.samples[name] = dict(sample, seen=now)
        return 204

    def snapshot(self, now):
        result = []
        with self.lock:
            for name in self.keys.values():
                item = self.samples.get(name, {})
                expired = now - item.get('seen', self.joined.get(name, self.start)) >= self.ttl
                state = 'bad' if expired else 'ok' if item else 'wait'
                result.append(dict(item, name=name, state=state))
        return result


class Intake(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != '/v1/metrics':
            return self.send_error(404)
        reg = self.server.registry
        auth = self.headers.get('Authorization', '')
        if auth.startswith('Enroll ') and hasattr(reg, 'enroll'):
            code = reg.enroll(auth[7:], self.headers.get('X-Agent-Digest', ''))
            self.send_response(code)
            self.end_headers()
            return
        name = reg.authenticate(auth)
        if not name:
            return self.send_error(401)
        if self.headers.get_content_type() != 'application/json':
            return self.send_error(415)
        length = self.headers.get('Content-Length', '')
        if ('Transfer-Encoding' in self.headers or len(self.headers.get_all('Content-Length', [])) != 1
                or not re.fullmatch('[0-9]{1,4}', length) or not 1 <= int(length) <= 512):
            return self.send_error(413)
        try:
            body = self.rfile.read(int(length))
            if len(body) != int(length):
                raise ValueError
            code = reg.accept(name, json.loads(body))
        except (ValueError, OSError):
            code = 400
        self.send_response(code)
        self.end_headers()


def serve(registry, bind):
    if hasattr(registry, 'enroll') or registry.keys:
        server = ThreadingHTTPServer((bind, 8788), Intake)
        server.registry = registry
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server
