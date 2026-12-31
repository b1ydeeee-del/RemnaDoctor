"""Private settings, one-time agent enrollment and per-panel resource history."""
import hashlib
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit


def admin_key(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = directory / 'admin.key'
    if not file.exists():
        with file.open('x') as out:
            file.chmod(0o600)
            out.write(secrets.token_urlsafe(32))
    key = file.read_text().strip()
    if len(key) < 32:
        raise ValueError('Invalid data/admin.key')
    return key


def valid_name(value):
    return (isinstance(value, str) and value.isprintable() and value.strip() == value
            and 0 < len(value) <= 64 and not set(';=') & set(value))


class Hub:
    def __init__(self, base, directory, factory):
        self.base, self.factory = base, factory
        self.lock = threading.RLock()
        self.pending = {}
        self.monitors = {}
        self.names = {}
        self.running = False
        self.secret = admin_key(directory)
        path = directory / 'monitor.sqlite3'
        self.db = sqlite3.connect(path, check_same_thread=False)
        path.chmod(0o600)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS panels(id TEXT PRIMARY KEY, label TEXT UNIQUE, url TEXT UNIQUE, token TEXT);
            CREATE TABLE IF NOT EXISTS agents(panel TEXT, label TEXT, digest TEXT UNIQUE, PRIMARY KEY(panel,label));
            CREATE TABLE IF NOT EXISTS points(panel TEXT, host TEXT, slot INTEGER, cpu INTEGER, ram INTEGER, disk INTEGER,
                PRIMARY KEY(panel,host,slot));
            CREATE INDEX IF NOT EXISTS age ON points(slot);
        """)
        self.add('default', 'Default', base)
        for pid, name, url, token in self.db.execute('SELECT * FROM panels ORDER BY rowid'):
            self.add(pid, name, self.settings(url, token))

    def settings(self, url, token):
        return dict(self.base, PANEL_URL=url, PANEL_TOKEN=token, AGENT_KEYS='', LOG_FILE='')

    def add(self, pid, name, cfg):
        rows = self.db.execute('SELECT label,digest FROM agents WHERE panel=?', (pid,))
        keys = [cfg.get('AGENT_KEYS', '')] + [f'{n}={h}' for n, h in rows]
        m = self.factory(dict(cfg, AGENT_KEYS=';'.join(filter(None, keys)), PANEL_LABEL=name))
        m.record = lambda result, now: self.record(pid, result, now)
        self.monitors[pid] = m
        self.names[pid] = name
        if self.running:
            self.start_one(m)

    def start_one(self, monitor):
        threading.Thread(target=monitor.run, daemon=True).start()

    def start(self):
        with self.lock:
            self.running = True
            for monitor in self.monitors.values():
                self.start_one(monitor)

    def record(self, pid, result, now):
        if result['demo']:
            return
        rows = [('', result['resources'])]
        rows.extend((a['name'], a) for a in result['agents'] if a['state'] == 'ok')
        slot = now // 300
        try:
            with self.lock, self.db:
                if pid not in self.monitors:
                    return
                self.db.executemany('INSERT OR REPLACE INTO points VALUES(?,?,?,?,?,?)',
                                    [(pid, name, slot, v['cpu'], v['ram'], v['disk']) for name, v in rows])
                self.db.execute('DELETE FROM points WHERE slot < ?', (slot - 8640,))
        except sqlite3.Error:
            result['storage'] = False

    def series(self, pid, host, days):
        group = {1: 1, 7: 6, 30: 24}[days]
        end = int(time.time()) // 300
        start = end - days * 288 + 1
        with self.lock:
            rows = self.db.execute("""SELECT (slot-?)/?,round(avg(cpu)),round(avg(ram)),round(avg(disk))
                FROM points WHERE panel=? AND host=? AND slot BETWEEN ? AND ? GROUP BY 1 ORDER BY 1""",
                (start, group, pid, host, start, end))
            values = {i: v for i, *v in rows}
        return [[(start+i*group)*300, *values.get(i, [None]*3)] for i in range(days*288//group)]

    def view(self, pid):
        with self.lock:
            m = self.monitors[pid]
            return m, dict(self.names)

    def configure(self, pid, body):
        with self.lock:
            m = self.monitors[pid]
            action = body.get('action')
            name = body.get('name')
            if action == 'panel' and valid_name(name):
                url, token = body.get('url'), body.get('token')
                if not isinstance(url, str) or not isinstance(token, str):
                    raise ValueError
                url = url.rstrip('/').removesuffix('/api')
                u = urlsplit(url)
                if (u.scheme != 'https' or not u.hostname or u.username is not None
                        or u.query or u.fragment or u.port == 0 or not url.isascii()
                        or any(c.isspace() for c in url) or not re.fullmatch('[!-~]{1,2048}', token)
                        or name in self.names.values() or len(self.names) >= 17
                        or url == self.base.get('PANEL_URL','').rstrip('/').removesuffix('/api')):
                    raise ValueError
                new = secrets.token_hex(8)
                with self.db:
                    self.db.execute('INSERT INTO panels VALUES(?,?,?,?)', (new, name, url, token))
                self.add(new, name, self.settings(url, token))
                return {'panel': new}
            if action == 'remove' and pid != 'default':
                with self.db:
                    self.db.execute('DELETE FROM panels WHERE id=?', (pid,))
                    self.db.execute('DELETE FROM agents WHERE panel=?', (pid,))
                    self.db.execute('DELETE FROM points WHERE panel=?', (pid,))
                m.stop.set()
                m.trigger.set()
                del self.monitors[pid], self.names[pid]
                self.pending = {k:v for k,v in self.pending.items() if v[0] != pid}
                return {'panel': 'default'}
            if action == 'invite' and valid_name(name) and name not in m.registry.keys.values():
                now = time.monotonic()
                self.pending = {k:v for k,v in self.pending.items() if v[2]>now and v[:2] != (pid,name)}
                code = secrets.token_hex(12)
                self.pending[code] = (pid, name, now+600)
                return {'code': code}
            if action == 'revoke' and valid_name(name):
                with self.db:
                    row = self.db.execute('SELECT digest FROM agents WHERE panel=? AND label=?',
                                          (pid, name)).fetchone()
                    if not row:
                        raise ValueError
                    self.db.execute('DELETE FROM agents WHERE panel=? AND label=?', (pid, name))
                    self.db.execute('DELETE FROM points WHERE panel=? AND host=?', (pid, name))
                with m.registry.lock:
                    m.registry.keys.pop(row[0], None)
                    m.registry.samples.pop(name, None)
                m.trigger.set()
                return {'panel': pid}
            raise ValueError

    def enroll(self, code, digest):
        if not re.fullmatch('[a-f0-9]{64}', digest):
            return 400
        with self.lock:
            invite = self.pending.pop(code, None)
            if not invite or invite[2] <= time.monotonic():
                return 401
            pid, name, _ = invite
            m = self.monitors[pid]
            if any(digest in x.registry.keys for x in self.monitors.values()):
                return 409
            try:
                with self.db:
                    self.db.execute('INSERT INTO agents VALUES(?,?,?)', (pid, name, digest))
            except sqlite3.Error:
                return 409
            if m.tracker is None:
                m.stop.set()
                m.trigger.set()
                self.add(pid, self.names[pid], self.base)
            else:
                with m.registry.lock:
                    m.registry.keys[digest] = name
                    m.registry.joined[name] = int(time.time())
                m.trigger.set()
            return 204

    def authenticate(self, header):
        with self.lock:
            for m in self.monitors.values():
                name = m.registry.authenticate(header)
                if name:
                    return m.registry, name
        return None

    def accept(self, target, sample):
        registry, name = target
        with self.lock:
            if name not in registry.keys.values():
                return 401
            return registry.accept(name, sample)


if __name__ == '__main__':
    print(admin_key(Path(__file__).resolve().parent / 'data'))
