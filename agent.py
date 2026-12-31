"""Outbound Linux host metrics. No inbound port or remote command channel."""
import argparse
import getpass
import hashlib
import http.client
import json
import os
import re
import secrets
import time
from urllib.parse import urlsplit

from tracking import resources


def endpoint(url):
    u = urlsplit(url)
    if (u.scheme != 'https' or not u.hostname or u.username is not None
            or u.query or u.fragment or u.path not in ('', '/', '/v1/metrics')
            or u.port == 0):
        raise ValueError('Expected HTTPS origin')
    return u.hostname, u.port or 443


def send(url, token, sample):
    host, port = endpoint(url)
    if not re.fullmatch('[a-f0-9]{64}', token):
        raise ValueError('Invalid agent key')
    client = http.client.HTTPSConnection(host, port, timeout=8)
    try:
        client.request('POST', '/v1/metrics', json.dumps(sample),
                       {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
        return client.getresponse().status
    finally:
        client.close()


def pair(url, code, target):
    host, port = endpoint(url)
    if not re.fullmatch('[a-f0-9]{24}', code) or not re.fullmatch(r'https://[A-Za-z0-9.\[\]:-]+/?', url):
        raise ValueError('Check HTTPS origin and pairing code')
    key = secrets.token_hex(32)
    client = http.client.HTTPSConnection(host, port, timeout=10)
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(f'AGENT_URL={url}\nAGENT_TOKEN={key}\nAGENT_INTERVAL=30\n')
        client.request('POST', '/v1/metrics', b'', {
            'Authorization': 'Enroll ' + code,
            'X-Agent-Digest': hashlib.sha256(key.encode()).hexdigest()})
        if client.getresponse().status != 204:
            raise ValueError('Enrollment rejected. Check URL or request a new code.')
    except Exception:
        os.unlink(target)
        raise
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--key', action='store_true', help='generate credentials locally')
    action.add_argument('--once', action='store_true', help='submit one sample and exit')
    action.add_argument('--pair', metavar='HTTPS_ORIGIN')
    parser.add_argument('--output', default='/etc/remnadoctor-agent.env')
    opts = parser.parse_args()
    if opts.pair:
        try:
            pair(opts.pair, getpass.getpass('Pairing code: ').strip(), opts.output)
        except (ValueError, OSError, http.client.HTTPException) as exc:
            parser.error(str(exc))
        print('Paired successfully')
        return 0
    if opts.key:
        key = secrets.token_hex(32)
        print('AGENT_TOKEN=' + key)
        print('AGENT_KEYS=server-name=' + hashlib.sha256(key.encode()).hexdigest())
        return 0
    url = os.getenv('AGENT_URL', '')
    token = os.getenv('AGENT_TOKEN', '')
    try:
        endpoint(url)
        period = int(os.getenv('AGENT_INTERVAL', '30'))
        if not 10 <= period <= 3600 or not re.fullmatch('[a-f0-9]{64}', token):
            raise ValueError
    except ValueError:
        parser.error('Check AGENT_URL, AGENT_TOKEN and AGENT_INTERVAL (10–3600 s)')
    _, prev = resources(None, '/')
    time.sleep(1)
    while True:
        sample, prev = resources(prev, '/')
        try:
            status = send(url, token, sample)
        except (OSError, http.client.HTTPException):
            status = None
        if status != 204:
            print('Metrics not accepted:', status or 'network or TLS error', flush=True)
        if opts.once:
            if status == 204:
                print('Metrics accepted')
            return int(status != 204)
        time.sleep(period)


if __name__ == '__main__':
    raise SystemExit(main())
