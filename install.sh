#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ "${1:-}" = agent ]; then
    [ "$#" -eq 2 ] || { echo 'Usage: sudo sh install.sh agent https://metrics.example.org' >&2; exit 2; }
    [ "$(id -u)" -eq 0 ] || { echo "Use sudo for systemd installation" >&2; exit 1; }
    /usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3,11))' || { echo 'Python 3.11+ required' >&2; exit 1; }
    systemctl --version >/dev/null
    if [ -e /etc/remnadoctor-agent.env ]; then
        echo 'Existing agent configuration found. No changes made.' >&2
        exit 1
    fi
    /usr/bin/python3 -B agent.py --pair "$2"
    install -d -m 755 /opt/remnadoctor-agent
    install -m 644 agent.py tracking.py /opt/remnadoctor-agent/
    install -m 644 remnadoctor-agent.service /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable --now remnadoctor-agent
    systemctl is-active remnadoctor-agent
    exit 0
fi
[ "$#" -eq 0 ] || exit 2
docker compose version >/dev/null
docker compose up -d --build
for i in $(seq 1 40); do
    if docker compose exec -T doctor python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8787/status', timeout=2).read()" 2>/dev/null; then
        echo 'RemnaDoctor: http://127.0.0.1:8787'
        echo 'Admin key (keep private): docker compose exec doctor python hub.py'
        exit 0
    fi
    sleep 1
done
echo 'Startup failed. Check docker compose logs doctor' >&2
exit 1
