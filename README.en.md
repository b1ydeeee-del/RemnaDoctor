# RemnaDoctor 0.4.0

[Русский](README.md) · Independent read-only diagnostics for Remnawave. Russian and English dashboard with light and dark themes. Python 3.11+ standard library only.

[Linux VPS agents and standalone monitoring](AGENTS.en.md)

## One-command install

For a fresh Linux installation with Git, Docker and Compose v2 run

```sh
git clone https://github.com/b1ydeeee-del/RemnaDoctor.git && cd RemnaDoctor && sh install.sh
```

Upgrade from 0.3.0 inside the existing folder using `git pull --ff-only && sh install.sh`. Back up and keep .env and the history volume. Existing settings and incident history load into the default profile.

1. Open http://127.0.0.1:8787 (SSH tunnel below for a VPS). Select EN, then Settings. Get the admin key on the server with `docker compose exec doctor python hub.py`, or `python3 hub.py` without Docker. Only enter it in the local UI.
2. Select Connect panel. Enter a unique name, HTTPS URL and API token without Bearer. Apply and verify HTTP status and nodes. Add up to 16 profiles. They run independently of the selected view. Telegram and polling interval are shared. LOG_FILE only applies to the default profile.
3. Select a profile and create an agent code using the node name. [Pair the agent](AGENTS.en.md). Pairing in a default profile without a panel enables standalone mode.
4. Resource history stores the last sample per five-minute slot for 30 days starting at upgrade. Weekly and 30-day charts show 30-minute and two-hour averages. The legend shows peaks of plotted values. Gaps indicate missing samples. Demo charts are synthetic.

The admin key protects settings changes. Viewing stays local and unauthenticated. Never expose port 8787. Protect data/admin.key, data/monitor.sqlite3 and backups in the history volume. API tokens are stored unencrypted on disk. Removing a web profile stops checks, revokes agents and removes resource samples. The separate incident JSON remains on disk. Manage .env credentials via the file.

## Run

Extract the archive. Run start.cmd on Windows or `python3 doctor.py` on Linux/macOS. Visit http://127.0.0.1:8787. Stop with Ctrl+C. An unconfigured installation starts in demo mode.

Alternatively run `docker compose up -d --build` with Compose v2. Stop with `docker compose down`. On a VPS, use `ssh -N -L 8787:127.0.0.1:8787 user@server` from your computer and visit the same local URL. Keep the port private. The UI has no password and assumes trusted local users.

## Alternative .env setup

Copy .env.example to .env, restrict file permissions and set the variables below. Use a separate token with the least privileges available to read nodes. Omit the Bearer prefix.

```ini
PANEL_URL=https://panel.example.org
PANEL_TOKEN=replace_with_your_token
INTERVAL=60
LOG_FILE=
```

Restart the process or run `docker compose up -d --force-recreate`. Check for HTTP 200. Only GET /api/nodes is issued, with verified HTTPS and no redirects. A base path and trailing /api are supported. Expected response is a list or a response-wrapped list containing name, isConnected, isConnecting and isDisabled, based on Python SDK 2.8.0. Maximum body size is 4 MiB. Check the URL for 404, token and proxy permissions for 401/403. Extra proxy authentication is unsupported.

## Incident history and alerts in 0.2

Update with `git pull --ff-only` and `docker compose up -d --build`. Keep your .env. Open incidents and the latest 200 closed events and changes persist in the history volume or local data directory per panel URL. Keep this private. It includes names, timestamps, failure categories, setting fingerprints and usage samples. Removing volumes destroys history.

- Times reflect polling observations, including possible gaps. API errors open one panel incident and preserve node state. Connecting leaves existing incidents open. The journal compares address, port, versions, disabled status and traffic settings across polls. Failure hints classify the last panel message.
- ETA uses positive usage growth over one to 24 hours for nodes with tracking and a limit. Counter drops reset the estimate. Future resets and provider billing are outside the model. Units are decimal GB.
- CPU and RAM reflect Linux /proc visible to the monitor. CPU needs two samples. Disk is the data filesystem. Remote hosts are not probed.
- Optional Telegram alerts require TG_BOT_TOKEN and TG_CHAT_ID in .env. Create a bot via @BotFather, start a chat, set both values and recreate the container. Use a trusted chat. The first observed failure and closure send node names, error categories or panel codes and elapsed time. One summary per poll, truncated to 3500 event characters. No retries. Check delivery status in the UI. Demo never sends messages.

## Scope

- DNS and certificate checks target the panel from the monitor. TLS warning below 14 whole days. Timing includes connection, TLS and response after the preliminary DNS check.
- Node states come from the panel. Disabled nodes are excluded from the active total. There are no direct node or end-user traffic probes.
- Up to 60 samples in memory, equally spaced by check order. Red dots indicate failures. Minimum interval 30 seconds, manual cooldown 5 seconds. Restart clears the chart.
- Optional LOG_FILE must be a readable text file. For Docker uncomment the panel.log line under volumes in compose.yaml, replace the host path and set LOG_FILE=/logs/panel.log. Grant UID 10001 read access. Recreate after log rotation if needed. English patterns match the last 500 lines within 256 KiB. Categories can overlap. Counts are hints and may include past incidents.
- JSON export replaces names with sequence numbers. Review remaining timestamps, versions, counts and statuses before sharing. Keep logs, credentials and .env private. Restrict Docker access.

## Tests

Run `python3 -m unittest -v` (openssl for HTTPS integration), `node --check web/app.js` and `docker compose config -q`. GitHub Actions includes a Docker demo smoke test.

[Remnawave docs](https://docs.rw/learn-en/nodes/) · [Python SDK](https://github.com/remnawave/python-sdk)
