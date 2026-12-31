# Linux agents

[Русский](AGENTS.ru.md) · [Home](README.en.md)

Each VPS submits only CPU, RAM and root disk utilization over outbound HTTPS every 30 seconds. No inbound port, remote commands, Docker or panel credentials on the VPS. Requires Linux /proc, Python 3.11+ and systemd for the service.

## Pair by code (0.4.0)

First set up the HTTPS proxy below. Forward Authorization and X-Agent-Digest to the same metrics endpoint. Select a profile in Settings and generate a one-time agent code. Codes expire in ten minutes or on restart. A new code for the same name replaces the previous one.

On a fresh Linux VPS with Git, Python 3.11+ and systemd substitute your domain and run

```sh
git clone https://github.com/b1ydeeee-del/RemnaDoctor.git && cd RemnaDoctor && sudo sh install.sh agent https://metrics.example.org
```

Enter the code at the hidden prompt. The installer stores the generated secret in /etc/remnadoctor-agent.env and installs the service. Existing files are not overwritten. Revoke paired agents by name in Settings. Manage manual keys in .env.

## Manual setup

1. On each VPS run `python3 agent.py --key` inside the project. Keep the printed AGENT_TOKEN secret on that VPS. Copy the AGENT_KEYS line containing its digest to the central .env. Replace server-name with the exact node name. Use unique names without semicolons or equals signs and separate keys per host. For example `AGENT_KEYS='London=digest1;Berlin=digest2'`. Use the printed digests, never the tokens.
2. On the monitor run `git pull --ff-only`, configure .env and run `docker compose up -d --build` or restart doctor.py. Port 8788 also receives pairing requests. Leave both panel settings blank for standalone agent monitoring.
3. On the monitor expose only POST /v1/metrics through a trusted TLS proxy. Host-based Caddy example with your own DNS and certificate

```caddyfile
metrics.example.org {
    @ingest {
        method POST
        path /v1/metrics
    }
    reverse_proxy @ingest 127.0.0.1:8788
    respond 404
}
```

Validate and reload Caddy. Keep HTTP ports 8788 and 8787 private. Avoid logging Authorization. Restrict sources to your VPS addresses where possible. Use trusted container networks. A containerized proxy has a different loopback interface.

4. On each remote VPS run from the project directory

```sh
sudo install -d -m 755 /opt/remnadoctor-agent
sudo install -m 644 agent.py tracking.py /opt/remnadoctor-agent/
sudo install -m 644 remnadoctor-agent.service /etc/systemd/system/
sudo touch /etc/remnadoctor-agent.env
sudo chmod 600 /etc/remnadoctor-agent.env
sudoedit /etc/remnadoctor-agent.env
```

Set AGENT_URL to your HTTPS origin, AGENT_TOKEN to the generated secret and AGENT_INTERVAL to 30. Use one KEY=value per line.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now remnadoctor-agent
sudo journalctl -u remnadoctor-agent -n 20 --no-pager
```

Restart the service after editing. Stop with `sudo systemctl disable --now remnadoctor-agent`. Revoke access by removing the digest and recreating the monitor container.

CPU is sampled from /proc/stat, RAM uses MemAvailable, disk reflects /. The UI polls every two seconds. AGENT_TIMEOUT defaults to 120 seconds (30–86400). Allow at least three send intervals (10–3600 seconds each). The receiver times out from startup or last arrival. Samples stay in memory and disappear on restart. Missing metrics may indicate a proxy, network or service issue. Alerts and history follow the monitor polling interval, so short gaps can be missed. Agent data is omitted from JSON exports.

Check the dashboard and service journal. 401 indicates a key or Authorization header problem, 404 a proxy route issue, 429 a repeat within five seconds. Check DNS and certificate trust for TLS errors. No redirects.
