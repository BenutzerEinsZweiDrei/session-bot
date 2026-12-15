# CLI reference

All commands are run as `python main.py <command>` (or `.venv/bin/python main.py …`).
All messages printed by the bot, the plugins and the sidecar are in English.

## Plugin commands (framework, no network needed)

| Command | Description |
|---|---|
| `plugins` | Shortcut for `plugin list`. |
| `plugin list` | Table of all plugins: state, enabled, description, last error. |
| `plugin info NAME` | Details of one plugin: version, state, effective configuration, last error. Exit code 1 for unknown names. |
| `plugin enable NAME` | Store an enable override in SQLite (`plugin:NAME`). Takes effect on the next start, or on `SIGHUP` for a running bot. |
| `plugin disable NAME` | Store a disable override. Same effect rules. |
| `plugin reload [NAME]` | Re-import and validate one plugin, or all plugins. Reports errors per plugin. |

Plugin enable/disable state resolution, highest priority first:

1. SQLite override `plugin:<name>` (set by `plugin enable/disable`)
2. `config/plugins.yml` → `plugins.<name>.enabled`
3. the plugin's own `default_enabled` (True, except `statistics`)

## Session backend commands

| Command | Backend | Description |
|---|---|---|
| `run-web` | sidecar | Run the bot with the plugin framework on the Session-Web sidecar. Subscribes to sidecar events, starts all enabled plugins, shuts down cleanly on SIGINT/SIGTERM, reloads plugins on SIGHUP. |
| `run` | session-python | Legacy polling loop with the `modules/` pipeline. Requires `SESSION_MNEMONIC`. |
| `status` | legacy | Show configuration and whether a mnemonic is available. |
| `test [--connect]` | legacy | Self-test: configuration, database, library import; `--connect` also opens a session (needs a mnemonic and network). |
| `send TO TEXT` | legacy | Send one direct message. `TO` must be a 66-character ID starting with `05`. Needs a mnemonic and network. |
| `poll` | legacy | Fetch and print pending messages once. Needs a mnemonic and network. |
| `groups` | legacy | List groups from `config/groups.yml`. session-python cannot query groups itself. |

## Legacy module switches

| Command | Description |
|---|---|
| `modules` | Module status as seen by the legacy `run` loop (`config` vs `override`). |
| `enable MODULE` / `disable MODULE` | Override for a legacy module. Stored under the key `MODULE` (no prefix), so it is **independent** of `plugin enable/disable`. |

## Scheduled messages (legacy scheduler, stored in SQLite)

```bash
python main.py schedule add <target> "text" --at "2026-12-20 09:00" [--timezone Europe/Berlin]
python main.py schedule add <target> "text" --daily "09:00" [--timezone Europe/Berlin]
python main.py schedule add <target> "text" --every 3600
python main.py schedule list
python main.py schedule remove <id>
```

Exactly one of `--at`, `--daily` or `--every` is required.

## Diagnostics

| Command | Description |
|---|---|
| `logs [-n N]` | Last N lines of `data/bot.log` (default 50). |
| `status` | See above. |

## Exit codes

- `0` success
- `1` error or invalid input (for example unknown plugin, invalid date format)
- `2` `run-web` could not reach the sidecar
