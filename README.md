# SessionBot

A modular, asyncio-based bot framework for the [Session](https://getsession.org) messenger.
It runs plugins (auto-replies, auto-moderation, welcome messages, quiet hours, scheduled
messages, chat commands) on top of two Session backends that are kept clearly separate.

> **Status: early development (v0.1.0).** The framework, plugins, CLI and tests are
> implemented and tested offline. Live operation against the Session network has **not**
> been verified end to end. See [Known limitations](docs/LIMITATIONS.md) before you run it
> with a real account.

---

## Features

- **Plugin framework** – automatic discovery, per-plugin enable/disable, config validation,
  error isolation (one broken plugin never stops the bot), ordered start/stop, reload.
- **Event bus** – `message`, `message_received`, `message_sent`, `connected`, `disconnected`,
  `status_changed`, `plugin_started`, `plugin_stopped`, `plugin_error`. Duplicate events are
  dropped, own messages are never treated as incoming.
- **Built-in plugins** – `autoreply`, `automod`, `welcome`, `nightmode`, `scheduler`
  (adapted from the original modules), plus `commands`, `statistics` and `example_logger`.
- **Role-based checks** – `owner`, `admin`, `trusted`, `user`, `blocked`, configured by Session
  ID. Internal bot convention, not a cryptographic identity (see [Security](SECURITY.md)).
- **Two Session backends**
  - `session-python` (legacy path, `run` / `send` / `poll`): direct-message transport.
  - **Session-Web sidecar** (`run-web`): a Node.js process that wraps the
    [session-web](https://github.com/portbuster1337/session-web) headless client and exposes a
    local HTTP/SSE API. The Python side never touches Session keys.
- **Python API client** – `session_api.Session` (asyncio, typed models, auto-reconnecting event
  subscription).
- **SQLite storage**, YAML configuration, a CLI for everything, and an offline test suite.

## Architecture at a glance

```
                  +-----------------------------------------+
                  |            SessionBot (Python)          |
  main.py run-web |  PluginManager ── EventBus ── Plugins   |
  ───────────────▶|        │               ▲                 |
                  |        ▼               │ session events  |
                  |   session_api.Session (async HTTP/SSE)  |
                  +--------│-------------------------------+
                           │ 127.0.0.1 only, bearer token
                  +--------▼-------------------------------+
                  |   session-sidecar (Node.js + TS)      |
                  |   session-web headless client         |
                  |   vault (encrypted, local)            |
                  +--------│-------------------------------+
                           │ Wisp relay → Session network
```

The legacy path (`main.py run`) talks to the Session network through `session-python` directly
and runs the original `modules/`. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Quick start

Linux (Debian/Ubuntu/Fedora-like):

```bash
git clone https://github.com/<you>/session-bot.git && cd session-bot
sh scripts/setup.sh                       # venv, Python deps, sidecar npm deps
cp config/permissions.example.yml config/permissions.yml   # optional, edit admin IDs
.venv/bin/python main.py plugins          # list plugins (no network needed)
```

Termux / Android (ARM64): see [docs/INSTALLATION.md](docs/INSTALLATION.md#termux--android).

Run the bot on the sidecar backend:

```bash
cd session-sidecar && npm start &         # local bridge on 127.0.0.1:8797
cd .. && .venv/bin/python main.py run-web
```

The first sidecar start needs an account: restore one with `SESSION_MNEMONIC`, or create a
throwaway test account with `SESSION_SIDECAR_CREATE_ACCOUNT=1`. Both are explained in
[docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Documentation

| Topic | Document |
|---|---|
| Installation (Linux, Termux/Android) | [docs/INSTALLATION.md](docs/INSTALLATION.md) |
| Configuration reference | [docs/CONFIGURATION.md](docs/CONFIGURATION.md) |
| Running and operating the bot | [docs/OPERATION.md](docs/OPERATION.md) |
| CLI reference | [docs/CLI.md](docs/CLI.md) |
| Writing plugins | [docs/PLUGINS.md](docs/PLUGINS.md) |
| Architecture | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Sidecar HTTP API and Python client | [docs/API.md](docs/API.md) |
| Testing and CI | [docs/TESTING.md](docs/TESTING.md) |
| Known limitations | [docs/LIMITATIONS.md](docs/LIMITATIONS.md) |
| Security and privacy | [SECURITY.md](SECURITY.md) |
| Contributing | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Changes | [CHANGELOG.md](CHANGELOG.md) |

## What is verified, what is not

| Area | Verified by | Live-verified against Session network? |
|---|---|---|
| Plugin framework, bus, permissions, config | Offline unit and integration tests | n/a |
| Legacy modules through the adapter | Offline integration tests | No |
| `session_api` ↔ sidecar | Integration tests with a local sidecar and an unreachable relay | No |
| session-python transport (DMs) | Offline roundtrip tests with real crypto | No (one read-only live check only) |
| Session-Web sidecar, Groups v2 code | Upstream unit tests (100) run by us; TypeScript typecheck | **No** |
| Groups v2 interoperability with libsession-util | Not run (oracle build failed on Termux) | **No** |

Groups v2 support is therefore **not** validated end to end. Do not rely on it for anything
important until live tests have been run and documented.

## Configuration in one minute

| File | Purpose | In git? |
|---|---|---|
| `config/bot.yml` | name, timezone, poll interval, proxy | yes |
| `config/plugins.yml` | enable/disable plugins | yes |
| `plugins/<name>/config.yml` | per-plugin settings | yes |
| `config/permissions.yml` | role lists (session IDs) | **no** – copy from `*.example.yml` |
| `config/groups.yml` | group settings (session IDs) | **no** – copy from `*.example.yml` |
| `.env` / environment | `SESSION_MNEMONIC`, sidecar token, … | **no** – see `.env.example` |

## Security summary

- Recovery phrases, vault passwords and sidecar tokens are read from the environment or from
  git-ignored files. They are never logged.
- The sidecar listens on `127.0.0.1` only and requires a bearer token on every endpoint except
  `/health`.
- The repository contains no account data. `scripts/check_repo_hygiene.py` and CI enforce this.
- Read [SECURITY.md](SECURITY.md) for the threat model and how to report problems.

## Development

```bash
python -m unittest discover -s tests      # Python tests (offline)
python -m ruff check .                    # lint
python scripts/check_repo_hygiene.py      # secret / personal-data check
cd session-sidecar && npm run check       # TypeScript typecheck
```

See [docs/TESTING.md](docs/TESTING.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## License

No license has been chosen yet. Until one is added, all rights are reserved by the author and
the code may not be reused. The Session-Web dependency is GPL-3.0; see
[docs/LIMITATIONS.md](docs/LIMITATIONS.md#licensing).

## Acknowledgements

- [session-web](https://github.com/portbuster1337/session-web) – headless Session client used by
  the sidecar.
- [session-python](https://pypi.org/project/session-python/) – legacy Python transport.
- The Session project and its protocol documentation.
