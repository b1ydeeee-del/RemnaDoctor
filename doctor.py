"""Read-only Remnawave health monitor. Python 3.11+."""
import http.client
import json
import os
import re
import socket
import ssl
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from receiver import Registry, serve
from tracking import Tracker, demo_details, metadata

ROOT = Path(__file__).resolve().parent
RULES = {
    'timeout': r'timed? ?out|deadline exceeded|ETIMEDOUT',
    'refused': r'connection refused|ECONNREFUSED',
    'dns': r'ENOTFOUND|EAI_AGAIN|no such host|name or service not known',
    'tls': r'x509|certificate (?:has expired|verify failed)|tls handshake',
    'auth': r'unauthorized|forbidden|invalid token',
    'memory': r'out of memory|oom-kill',
}


def config():
    cfg = {}
    if (ROOT / '.env').exists():
        for line in (ROOT / '.env').read_text(encoding='utf-8-sig').splitlines():
            if line.strip() and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    cfg.update(os.environ)
    return cfg


def logs(path):
    if not path:
        return None
    try:
        p = Path(path)
        if not p.is_file():
            return False
        with p.open('rb') as f:
            size = f.seek(0, 2)
            f.seek(max(0, size - 262144))
            lines = f.read(262144).decode(errors='replace').splitlines()[-500:]
        return {k: sum(bool(re.search(pattern, s, re.I)) for s in lines)
                for k, pattern in RULES.items()}
    except OSError:
        return False


def nodes(data):
    items = data.get('response') if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError
    result = []
    for n in items:
        if not isinstance(n, dict) or not isinstance(n.get('name'), str):
            raise ValueError
        disabled, connected, pending = (n.get(k) for k in
                                        ('isDisabled', 'isConnected', 'isConnecting'))
        if not all(isinstance(v, bool) for v in (disabled, connected, pending)):
            raise ValueError
        state = 'off' if disabled else 'wait' if pending else 'ok' if connected else 'bad'
        users = n.get('usersOnline')
        hints = dict(timeout='Тайм-аут', refused='Отказ в соединении', dns='Ошибка DNS',
                     tls='Ошибка TLS', auth='Ошибка доступа', memory='Нехватка памяти')
        msg = str(n.get('lastStatusMessage') or '')[:2048]
        hint = next((hints[k] for k, rule in RULES.items() if re.search(rule, msg, re.I)), None)
        result.append(dict(_meta=metadata(n), hint=hint if state == 'bad' else None, name=n['name'][:100], state=state,
                           users=users if state == 'ok' and type(users) is int else None,
                           version=str(n.get('nodeVersion') or '—')[:32]))
    if len({item['_meta'][0] for item in result}) != len(result):
        raise ValueError
    return result


def demo():
    return dict(demo=True, dns='ok', tls=64, api=200, ms=83,
                logs=dict(timeout=4, refused=2, dns=0, tls=0, auth=0, memory=0),
                nodes=[dict(name=name, state=state, users=users, version='2.8.0')
                       for name, state, users in [
                           ('Frankfurt 01', 'ok', 12), ('Amsterdam 02', 'bad', None),
                           ('Helsinki 03', 'ok', 7), ('Warsaw 04', 'ok', 5),
                           ('Stockholm 05', 'off', None)]])


def inspect(cfg):
    url = cfg.get('PANEL_URL', '').rstrip('/')
    token = cfg.get('PANEL_TOKEN', '')
    if not url and not token:
        if cfg.get('AGENT_KEYS'):
            return dict(demo=False, standalone=True, dns=None, tls=None, api=None,
                        ms=None, nodes=None, logs=logs(cfg.get('LOG_FILE')))
        return demo()
    out = dict(demo=False, dns=None, tls=None, api=None, ms=None,
               nodes=None, logs=logs(cfg.get('LOG_FILE')))
    conn = None
    stage = 'config'
    try:
        u = urlsplit(url)
        if (u.scheme != 'https' or not u.hostname or u.username is not None
                or u.query or u.fragment or not token or not token.isascii()
                or not token.isprintable()):
            raise ValueError
        port = u.port or 443
        stage = 'dns'
        socket.getaddrinfo(u.hostname, port, type=socket.SOCK_STREAM)
        out['dns'] = 'ok'
        stage = 'connect'
        conn = http.client.HTTPSConnection(u.hostname, port, timeout=6,
                                           context=ssl.create_default_context())
        start = time.monotonic()
        conn.connect()
        expiry = ssl.cert_time_to_seconds(conn.sock.getpeercert()['notAfter'])
        out['tls'] = int((expiry - time.time()) // 86400)
        stage = 'api'
        prefix = u.path.removesuffix('/api')
        conn.request('GET', prefix + '/api/nodes',
                     headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'})
        response = conn.getresponse()
        out['api'] = response.status
        if response.status == 200:
            raw = response.read(4194305)
            stage = 'schema'
            if len(raw) > 4194304:
                raise ValueError
            out['nodes'] = nodes(json.loads(raw))
        out['ms'] = round((time.monotonic() - start) * 1000)
    except ssl.SSLError:
        out['error'] = 'tls'
    except socket.gaierror:
        out['error'] = 'dns'
    except TimeoutError:
        out['error'] = 'timeout'
    except (ValueError, OSError, http.client.HTTPException, RecursionError):
        out['error'] = stage
    finally:
        if conn:
            conn.close()
    return out


class Monitor:
    def __init__(self, cfg):
        self.cfg = cfg
        self.registry = Registry(cfg)
        self.period = max(30, int(cfg.get('INTERVAL', 60)))
        self.history = deque(maxlen=60)
        self.lock = threading.Lock()
        self.snapshot = {}
        self.trigger = threading.Event()
        self.tracker = Tracker(cfg, ROOT / 'data') if (cfg.get('PANEL_URL') or cfg.get('PANEL_TOKEN') or self.registry.keys) else None

    def check(self):
        result = inspect(self.cfg)
        now = int(time.time())
        if result['demo']:
            demo_details(result, now)
        else:
            result['agents'] = self.registry.snapshot(now)
            self.tracker.apply(result, self.cfg, now)
        if result['demo'] and not self.history:
            self.history.extend([now - i*self.period, v] for i, v in
                                zip(range(59, 0, -1), ([75, 82, 71, 94, 88, 104, 79, 83]*8)[:59]))
        self.history.append([now, result['ms'] if result['api'] == 200 and not result.get('error') else None])
        self.snapshot = dict(result, time=now, interval=self.period, history=list(self.history))

    def run(self):
        while True:
            self.trigger.clear()
            with self.lock:
                self.check()
            self.trigger.wait(self.period)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.respond(False)

    def do_POST(self):
        self.respond(True)

    def respond(self, post):
        if self.headers.get('Host', '').lower() not in ('127.0.0.1:8787', 'localhost:8787'):
            return self.send_error(403)
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            return self.send_error(403)
        monitor = self.server.monitor
        if post:
            if self.path != '/check' or self.headers.get('X-Doctor') != '1':
                return self.send_error(403)
            if time.time() - monitor.snapshot.get('time', 0) >= 5 and not monitor.lock.locked():
                monitor.trigger.set()
            body, kind = b'{}', 'application/json'
        elif self.path == '/status':
            view = dict(monitor.snapshot, busy=monitor.lock.locked() or monitor.trigger.is_set())
            if monitor.registry.keys:
                view['agents'] = monitor.registry.snapshot(int(time.time()))
                view['serverTime'] = int(time.time())
            body = json.dumps(view).encode()
            kind = 'application/json'
        elif self.path in ('/', '/app.js', '/style.css'):
            name = self.path[1:] or 'index.html'
            body = (ROOT / 'web' / name).read_bytes()
            kind = {'/': 'text/html', '/app.js': 'text/javascript', '/style.css': 'text/css'}[self.path]
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)


if __name__ == '__main__':
    server = ThreadingHTTPServer((os.getenv('DOCTOR_BIND', '127.0.0.1'), 8787), Handler)
    server.monitor = Monitor(config())
    serve(server.monitor.registry, os.getenv('DOCTOR_BIND', '127.0.0.1'))
    threading.Thread(target=server.monitor.run, daemon=True).start()
    print('RemnaDoctor - http://127.0.0.1:8787', flush=True)
    server.serve_forever()
