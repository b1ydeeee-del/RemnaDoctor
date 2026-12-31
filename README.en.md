# RemnaDoctor 0.1.0

[Русский](README.md) · Independent read-only diagnostics for Remnawave. The dashboard is in Russian. Python 3.11+ standard library only.

## Run

Extract the archive. Run start.cmd on Windows or `python3 doctor.py` on Linux/macOS. Visit http://127.0.0.1:8787. Stop with Ctrl+C. Both connection settings blank enable synthetic demo data.

Alternatively run `docker compose up -d --build` with Compose v2. Stop with `docker compose down`. On a VPS, use `ssh -N -L 8787:127.0.0.1:8787 user@server` from your computer and visit the same local URL. Keep the port private. The UI has no password and assumes trusted local users.

## Connect

Copy .env.example to .env, restrict file permissions and set the variables below. Use a separate token with the least privileges available to read nodes. Omit the Bearer prefix.

```ini
PANEL_URL=https://panel.example.org
PANEL_TOKEN=replace_with_your_token
INTERVAL=60
LOG_FILE=
```

Restart the process or run `docker compose up -d --force-recreate`. Check for HTTP 200. Only GET /api/nodes is issued, with verified HTTPS and no redirects. A base path and trailing /api are supported. Expected response is a list or a response-wrapped list containing name, isConnected, isConnecting and isDisabled, based on Python SDK 2.8.0. Maximum body size is 4 MiB. Check the URL for 404, token and proxy permissions for 401/403. Extra proxy authentication is unsupported.

## Scope

- DNS and certificate checks target the panel from the monitor. TLS warning below 14 whole days. Timing includes connection, TLS and response after the preliminary DNS check.
- Node states come from the panel. Disabled nodes are excluded from the active total. There are no direct node or end-user traffic probes.
- Up to 60 samples in memory, equally spaced by check order. Red dots indicate failures. Minimum interval 30 seconds, manual cooldown 5 seconds. Restart clears history.
- Optional LOG_FILE must be a readable text file. For Docker uncomment the volumes block in compose.yaml, replace the host path and set LOG_FILE=/logs/panel.log. Grant UID 10001 read access. Recreate after log rotation if needed. English patterns match the last 500 lines within 256 KiB. Categories can overlap. Counts are hints and may include past incidents.
- JSON export replaces names with sequence numbers. Review remaining timestamps, versions, counts and statuses before sharing. Keep logs, credentials and .env private. Restrict Docker access.

## Tests

Run `python3 -m unittest -v` (openssl for HTTPS integration), `node --check web/app.js` and `docker compose config -q`. GitHub Actions includes a Docker demo smoke test.

[Remnawave docs](https://docs.rw/learn-en/nodes/) · [Python SDK](https://github.com/remnawave/python-sdk)
