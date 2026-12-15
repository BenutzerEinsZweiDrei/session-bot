# Configuration reference

Configuration has three sources. Environment variables win over files, and files are never
rewritten by the bot.

| Source | Purpose | Committed? |
|---|---|---|
| `config/*.yml` | bot settings, plugin enablement, legacy module settings | yes (defaults) |
| `plugins/<name>/config.yml` | settings of a framework plugin | yes (defaults) |
| `config/permissions.yml`, `config/groups.yml` | personal lists (session IDs) | **no** – copy from `*.example.yml` |
| `config/secrets.yml` | legacy mnemonic (alternative to env var) | **no** |
| environment / `.env` | secrets and runtime options | **no** – see `.env.example` |

Missing files are fine: every file has defaults. Invalid values produce a message that names
the file and the problem, and only the affected plugin is disabled.

## `config/bot.yml`

```yaml
bot:
  name: SessionBot
  timezone: Europe/Berlin      # used for scheduled messages and quiet hours
  poll_interval_seconds: 5     # legacy `run` loop only
  proxy: ""                    # legacy transport only, e.g. socks5h://host:port

modules:                       # legacy `run` loop switches
  automod: true
  welcome: true
  autoreply: true
  nightmode: true
  scheduler: true
```

## `config/plugins.yml`

Enablement of framework plugins. Unknown plugin names are ignored; missing entries use the
plugin's default.

```yaml
plugins:
  autoreply:
    enabled: true
  automod:
    enabled: true
  scheduler:
    enabled: true
  nightmode:
    enabled: true
  welcome:
    enabled: true
  commands:
    enabled: true
  statistics:
    enabled: false
  example_logger:
    enabled: true
```

A non-boolean `enabled` value is rejected with a message naming the plugin.

## Plugin-specific settings

| Plugin | Settings file | Keys |
|---|---|---|
| `commands` | `plugins/commands/config.yml` | `prefix` (one character, default `!`) |
| `statistics` | `plugins/statistics/config.yml` | `flush_seconds` (integer ≥ 5, default 300) |
| `example_logger` | `plugins/example_logger/config.yml` | `log_events` (list of event names) |
| `autoreply`, `automod`, `welcome`, `nightmode`, `scheduler` (legacy adapters) | **`config/<name>.yml`** | see below |

The five legacy modules read their configuration from `config/<name>.yml` (the same files the
original modules always used), not from `plugins/<name>/config.yml`.

```yaml
# config/autoreply.yml
autoreply:
  enabled: true
  rules:
    - match: keyword            # keyword | regex
      pattern: "hallo"
      reply: "Hallo! Wie kann ich dir helfen?"
      case_sensitive: false
```

```yaml
# config/automod.yml
automod:
  enabled: true
  flood: {max_messages: 5, window_seconds: 10}
  repeated: {max_repeats: 3, window_seconds: 60}
  keywords: []
  regex_patterns: []
  exempt_users: []
```

Automod warns the sender by direct message. It never deletes messages from other users (see
[LIMITATIONS.md](LIMITATIONS.md#moderation)).

Other files: `config/welcome.yml` (`welcome.enabled`, `welcome.message`),
`config/nightmode.yml` (`quiet_start`, `quiet_end`, optional `away_message`, `exempt_users`),
`config/scheduler.yml` (`scheduler.enabled`).

## `config/permissions.yml` (copy from `permissions.example.yml`)

```yaml
# Quote every session ID. YAML would parse an all-digit ID as a number.
owner:
  - "05…66 hex characters…"
admin: []
trusted: []
blocked: []
```

Roles, highest first: `blocked` (always denied, overrides everything), `owner` (4), `admin` (3),
`trusted` (2), `user` (1, default for every ID not listed).

Roles are an **internal bot convention**. They are checked against the sender ID that the
messaging layer reports. They are not a cryptographic proof of identity. See
[SECURITY.md](../SECURITY.md).

## `config/groups.yml` (legacy only, copy from `groups.example.yml`)

Settings per group ID for the legacy path. session-python cannot query group membership, so
group IDs must be entered by hand. The sidecar path obtains groups from the account and does
not use this file.

## Session account

The bot needs a Session account. Two ways to provide one:

1. **Restore your own account (recommended for real use).** Provide the 13-word recovery phrase
   as the environment variable `SESSION_MNEMONIC` for the first start of the sidecar. The phrase
   is read only when the vault contains no account yet.
2. **Throwaway test account.** Set `SESSION_SIDECAR_CREATE_ACCOUNT=1` on the first start. The
   account has no recovery phrase stored anywhere; it is for tests only.

Never commit a recovery phrase, not even in a test file. The hygiene check in CI looks for
phrase-like lines and fails on them.

## Environment variables

### Bot (Python)

| Variable | Default | Used by |
|---|---|---|
| `SESSION_MNEMONIC` | – | legacy path (`run`, `send`, `poll`, `test --connect`) |
| `SESSION_SIDECAR_URL` | `http://127.0.0.1:8797` | `session_api` and `run-web` |
| `SESSION_SIDECAR_TOKEN` | – | bearer token for the sidecar |
| `SESSION_SIDECAR_TOKEN_FILE` | `session-sidecar/data/token` | token file, if `SESSION_SIDECAR_TOKEN` is empty |
| `SESSION_SIDECAR_PORT` | `8797` | used to build the default URL when `SESSION_SIDECAR_URL` is unset |

### Sidecar (Node.js)

| Variable | Default | Meaning |
|---|---|---|
| `SESSION_SIDECAR_PORT` | `8797` | HTTP port, bound to `127.0.0.1` |
| `SESSION_SIDECAR_DATA` | `session-sidecar/data` | directory for vault, token and password |
| `SESSION_SIDECAR_TOKEN` | token file | fixed bearer token |
| `SESSION_VAULT_PASSWORD` | generated, stored in `data/vault.pw` (mode 0600) | encrypts the vault. **Losing it makes the vault unreadable.** |
| `SESSION_MNEMONIC` | – | restore an account when the vault is empty |
| `SESSION_MNEMONIC_DISPLAY_NAME` | – | display name when creating/restoring |
| `SESSION_SIDECAR_CREATE_ACCOUNT` | `0` | `1` allows creating a throwaway account |
| `SESSION_RELAYS` | Session-Web public relays | comma-separated `wss://` relays (or `ws://127.0.0.1:…` for a local relay) |
| `SESSION_SIDECAR_FAST_KDF` | `0` | `1` uses a weak key-derivation setting. **Tests only.** |

If you change `SESSION_SIDECAR_DATA`, point the bot at the matching token file with
`SESSION_SIDECAR_TOKEN_FILE`.

## Logging

Logs go to stdout and to `data/bot.log`. Tokens, mnemonics, vault passwords and recovery
phrases are never written to a log. The bundled plugins log event metadata and truncated IDs
(first 8 characters), never message text. Your own full session ID is not logged. Third-party
plugins are responsible for what they log.
