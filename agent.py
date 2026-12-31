"""Outbound Linux host metrics. No inbound port or remote command channel."""
import argparse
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--key', action='store_true', help='generate credentials locally')
    action.add_argument('--once', action='store_true', help='submit one sample and exit')
    opts = parser.parse_args()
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
