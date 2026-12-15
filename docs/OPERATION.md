# Operation

## Running the bot

### Sidecar backend (recommended)

1. Start the sidecar. It binds to `127.0.0.1:8797` and writes its token to
   `session-sidecar/data/token` on first start.

   ```bash
   cd session-sidecar
   npm start                       # foreground; use tmux/screen/nohup for background
   ```

   The first start needs an account. See [CONFIGURATION.md](CONFIGURATION.md#session-account).
   Wait for `session-sidecar listening on http://127.0.0.1:8797` in the log.

2. Check that the sidecar answers:

   ```bash
   curl -s http://127.0.0.1:8797/health            # {"ok":true}
   ```

3. Start the bot:

   ```bash
   cd ..
   .venv/bin/python main.py run-web
   ```

   Expected log sequence:

   ```
   plugin <name> loaded (enabled=True)           # one line per plugin
   plugin <name> started
   connected to sidecar: session_id=05abcdef... net_status=connecting
   ```

   If the sidecar is not running, the bot stops with exit code 2 and a clear message.

### Legacy backend (session-python)

```bash
export SESSION_MNEMONIC="word1 … word13"        # or config/secrets.yml
.venv/bin/python main.py run                    # polling loop with the legacy modules
```

Use this only if you need the session-python transport. It has no Groups v2 support.

### Stopping

`Ctrl+C` or `SIGTERM` stops the bot cleanly: the event subscription is closed, every plugin
receives `stop()` in reverse priority order, the database is closed. The sidecar is stopped
separately (`Ctrl+C` in its terminal).

### Reloading plugins without a restart

```bash
.venv/bin/python main.py plugin enable scheduler       # writes the override to SQLite
kill -HUP <pid of run-web>                             # the running bot reloads all plugins
```

`SIGHUP` re-imports every plugin, re-reads its configuration and restarts the enabled ones.
Plugins that fail validation are marked `error` in the log and skipped; the rest keep running.

## Running as a service

Example systemd unit on Linux (adjust paths and user):

```ini
# /etc/systemd/system/sessionbot-sidecar.service
[Unit]
Description=SessionBot Session-Web sidecar
After=network-online.target

[Service]
WorkingDirectory=/opt/session-bot/session-sidecar
EnvironmentFile=/etc/sessionbot/env          # chmod 600, owned by the service user
ExecStart=/usr/bin/npm start
Restart=on-failure
User=sessionbot

[Install]
WantedBy=multi-user.target
```

```ini
# /etc/systemd/system/sessionbot.service
[Unit]
Description=SessionBot
After=sessionbot-sidecar.service
Requires=sessionbot-sidecar.service

[Service]
WorkingDirectory=/opt/session-bot
EnvironmentFile=/etc/sessionbot/env
ExecStart=/opt/session-bot/.venv/bin/python main.py run-web
Restart=on-failure
User=sessionbot

[Install]
WantedBy=multi-user.target
```

Keep secrets in the environment file, not in the unit file. The service user should own
`data/` and `session-sidecar/data/` and nothing else.

On Termux there is no systemd. Use `nohup`, a terminal multiplexer, or Termux:Boot, and
acquire a wake lock with `termux-wake-lock`.

## Logs and diagnostics

| What | Where |
|---|---|
| Bot log (stdout and file) | `data/bot.log` |
| Last lines | `python main.py logs -n 100` |
| Sidecar log | its stdout (or your service manager's journal) |
| Plugin state and last error | `python main.py plugin list` / `plugin info NAME` |
| Configuration and database check | `python main.py test` |

Log levels: INFO for lifecycle and events, WARNING for recoverable problems (for example a
seed node that did not answer), ERROR for a failed plugin or handler. A plugin error is logged
with the plugin name, so the source is always identifiable.

## Health and state

- `GET /health` on the sidecar: liveness, no authentication.
- `GET /v1/status` on the sidecar: `connected`, `net_status` (`starting`, `connecting`, `online`,
  `offline`), `groups`, `sse_subscribers`.
- `python main.py plugin list`: state of every plugin (`loaded`, `running`, `stopped`,
  `disabled`, `error`).

## Common problems

| Symptom | Cause and fix |
|---|---|
| `cannot reach the session-sidecar at …` | Sidecar not running, wrong port, or `SESSION_SIDECAR_URL` mismatch. |
| `unauthorized: missing or invalid bearer token` (401) | Token mismatch. Check `SESSION_SIDECAR_TOKEN_FILE` or the token file location after changing `SESSION_SIDECAR_DATA`. |
| `No Session account in this vault` | First start without `SESSION_MNEMONIC` or `SESSION_SIDECAR_CREATE_ACCOUNT=1`. |
| `net_status` stays `offline` or `connecting` | No route to the Wisp relays. Check internet access, or set `SESSION_RELAYS` to a reachable relay. |
| Plugin in state `error` | Read `plugin info NAME`: it shows the validation or import error. |
| `permissions.yml is invalid YAML` in the log | Fix the syntax; the file is ignored until then. |
| Vault cannot be opened after a password change | `SESSION_VAULT_PASSWORD` must match the one used when the vault was created. There is no recovery. |

## Backups

Back up these, and keep the backups encrypted and private:

- `session-sidecar/data/vault.json` and the vault password (the password is either in
  `SESSION_VAULT_PASSWORD` or in `data/vault.pw`)
- `data/bot.db` (legacy state, overrides, schedules)
- your recovery phrase, stored offline

Never put backups in the repository.
