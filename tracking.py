"""Bounded local event history, resource samples and opt-in notifications."""
import hashlib
import http.client
import json
import os
import re
import shutil
import tempfile
from pathlib import Path


FIELDS = {'address': 'адрес', 'port': 'порт', 'nodeVersion': 'версия ноды',
          'xrayVersion': 'версия Xray', 'isDisabled': 'отключение',
          'trafficLimitBytes': 'лимит', 'trafficResetDay': 'день сброса',
          'isTrafficTrackingActive': 'учёт трафика'}


def digest(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


def metadata(n):
    key = digest(n.get('uuid') or n['name'])
    settings = {label: digest(n[k]) for k, label in FIELDS.items() if k in n}
    used, limit = n.get('trafficUsedBytes'), n.get('trafficLimitBytes')
    traffic = None
    if (n.get('isTrafficTrackingActive') and type(used) in (float, int)
            and type(limit) in (float, int) and 0 <= used < 2**64 and 0 < limit < 2**64):
        traffic = dict(used=int(used), limit=int(limit))
    return key, settings, traffic


def forecast(node, old, now):
    traffic = node.get('traffic')
    if not traffic:
        return []
    used = traffic['used']
    points = old.get('samples', [])
    if points and (points[-1][1] > used or points[-1][0] > now):
        points = []
    points = [p for p in points if p[0] >= now - 86400]
    if not points or now - points[-1][0] >= 300:
        points.append([now, used])
    elapsed, growth = now - points[0][0], used - points[0][1]
    left = traffic['limit'] - used
    traffic['eta'] = 0 if left <= 0 else None
    if left > 0 and elapsed >= 3600 and growth > 0:
        traffic['eta'] = round(left * elapsed / growth)
    traffic['window'] = elapsed
    # Keep the latest counter separately from the five-minute samples.
    return points


def resources(previous, directory):
    result = dict(cpu=None, ram=None, disk=None)
    current = None
    try:
        disk = shutil.disk_usage(directory)
        result['disk'] = round(100 * disk.used / disk.total)
        memory = {s.split(':')[0]: int(s.split()[1])
                  for s in Path('/proc/meminfo').read_text().splitlines() if s.strip()}
        result['ram'] = round(100 * (1 - memory['MemAvailable']/memory['MemTotal']))
        values = list(map(int, Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
        current = sum(values), sum(values[3:5])
        if previous and current[0] > previous[0]:
            busy = 1 - (current[1]-previous[1])/(current[0]-previous[0])
            result['cpu'] = round(100 * min(1, max(0, busy)))
    except (OSError, KeyError, ValueError, IndexError, ZeroDivisionError):
        pass
    return result, current


def deliver(cfg, messages):
    token, chat = cfg.get('TG_BOT_TOKEN'), cfg.get('TG_CHAT_ID')
    if not token and not chat:
        return 'off'
    if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', token or '') or not chat:
        return 'config'
    if not messages:
        return 'ready'
    client = http.client.HTTPSConnection('api.telegram.org', timeout=5)
    try:
        body = json.dumps(dict(chat_id=chat, text='RemnaDoctor\n'+'\n'.join(messages)[:3500],
                               link_preview_options={'is_disabled': True}))
        client.request('POST', '/bot'+token+'/sendMessage', body,
                       {'Content-Type': 'application/json'})
        response = client.getresponse()
        if response.status == 200 and json.loads(response.read(65536)).get('ok'):
            return 'sent'
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        pass
    finally:
        client.close()
    return 'failed'


class Tracker:
    def __init__(self, cfg, directory):
        self.directory = Path(directory)
        self.path = self.directory / (digest(cfg.get('PANEL_URL', '').rstrip('/')) + '.json')
        self.cpu = None
        self.events, self.active, self.previous = [], {}, {}
        self.storage = True
        self.telegram = None
        try:
            state = json.loads(self.path.read_text(encoding='utf8'))
            self.events, self.active, self.previous = (state[k] for k in ('events', 'active', 'previous'))
            if not isinstance(self.events, list) or not all(isinstance(d, dict) for d in (self.active, self.previous)):
                raise ValueError
        except FileNotFoundError:
            pass
        except (OSError, KeyError, ValueError, TypeError):
            self.events, self.active, self.previous = [], {}, {}
            self.storage = False

    def save(self):
        if not self.storage:
            return False
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile('w', dir=self.directory, delete=False) as tmp:
                json.dump(dict(events=self.events, active=self.active, previous=self.previous), tmp)
            os.replace(tmp.name, self.path)
            return True
        except OSError:
            return False

    def apply(self, result, cfg, now):
        messages = []

        def observe(key, name, state, reason):
            event = self.active.get(key)
            if state == 'bad' and not event:
                self.active[key] = dict(name=name, start=now, reason=reason, end=None)
                messages.append(f'{name} — {reason}')
            elif event and state in ('ok', 'off', 'removed'):
                label = {'ok': 'Связь восстановлена', 'off': 'Отключена', 'removed': 'Нет в списке'}[state]
                self.events.insert(0, dict(self.active.pop(key), end=now, outcome=label))
                messages.append(f"{name} — {label.lower()} через {max(0, now-event['start'])} с")

        nodes = result['nodes']
        agent_keys = set()
        for agent in result.get('agents', []):
            key = 'agent-' + digest(agent['name'])
            agent_keys.add(key)
            observe(key, 'Агент · ' + agent['name'], agent['state'], 'Нет свежих метрик')
        for key in list(self.active):
            if key.startswith('agent-') and key not in agent_keys:
                observe(key, self.active[key]['name'], 'removed', '')
        if result.get('standalone'):
            pass
        elif nodes is None:
            code = result.get('error') or f"HTTP {result.get('api')}"
            observe('panel', 'API панели', 'bad', f'Ошибка проверки · {code}')
        else:
            observe('panel', 'API панели', 'ok', '')
            fresh = {}
            for node in nodes:
                key, settings, traffic = node.pop('_meta')
                name = node['name']
                old = self.previous.get(key, {})
                before = old.get('settings', {})
                changes = [k for k in settings if k in before and before[k] != settings[k]]
                if changes:
                    self.events.insert(0, dict(name=name, start=now, end=now,
                                               reason='Изменено · '+', '.join(changes), change=True))
                node['traffic'] = traffic
                if traffic and traffic['used'] < old.get('last', 0):
                    old = {}
                samples = forecast(node, old, now)
                fresh[key] = dict(name=name, settings=settings, samples=samples,
                                  last=traffic['used'] if traffic else 0)
                reason = node.get('hint') or 'Панель не видит ноду'
                observe(key, name, node['state'], reason)
            for key in self.previous.keys() - fresh.keys():
                observe(key, self.previous[key]['name'], 'removed', '')
            self.previous = fresh
        del self.events[200:]
        result['storage'] = self.save()
        result['resources'], self.cpu = resources(self.cpu, self.directory)
        if messages and cfg.get('PANEL_LABEL'):
            messages.insert(0, '[' + cfg['PANEL_LABEL'] + ']')
        status = deliver(cfg, messages)
        if status != 'ready' or self.telegram is None:
            self.telegram = status
        result.update(events=list(self.active.values())+self.events, telegram=self.telegram)


def demo_details(result, now):
    result['agents'] = [
        dict(name='Frankfurt 01', state='ok', cpu=34, ram=53, disk=65, seen=now-7),
        dict(name='Amsterdam 02', state='ok', cpu=12, ram=71, disk=41, seen=now-13),
        dict(name='Warsaw 04', state='bad', cpu=39, ram=58, disk=26, seen=now-243)]
    result.update(resources=dict(cpu=28, ram=57, disk=43), storage=None, telegram='off',
                  events=[dict(name='Агент · Warsaw 04', start=now-123, end=None, reason='Нет свежих метрик'),
                          dict(name='Amsterdam 02', start=now-960, end=None, reason='Тайм-аут'),
                          dict(name='Amsterdam 02', start=now-1200, end=now-1200,
                               reason='Изменено · порт', change=True),
                          dict(name='Warsaw 04', start=now-7800, end=now-7500,
                               reason='Панель не видит ноду', outcome='Связь восстановлена')])
    result['nodes'][0]['traffic'] = dict(used=1540000000000, limit=2000000000000,
                                          eta=318000, window=86400)
