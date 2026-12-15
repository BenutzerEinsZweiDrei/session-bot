# Architecture

SessionBot has two layers that talk to the Session network in different ways, plus a plugin
framework on top of them.

## Components

```
main.py                    CLI entry point (argparse)
core/
  framework/               plugin system (new)
    events.py              Event model, EventBus (dedup, error isolation, timeouts)
    manager.py             PluginManager: discovery, lifecycle, enable/disable, reload
    base.py                BasePlugin interface
    context.py             PluginContext handed to every plugin
    config.py              config/plugins.yml and plugins/<name>/config.yml loading
    permissions.py         owner/admin/trusted/user/blocked roles
    legacy.py              adapter that runs modules/ as plugins
    runner.py              `run-web`: sidecar events -> bus
  client.py                session-python wrapper (legacy transport)
  pipeline.py              legacy message pipeline (dedup, own-message filter)
  plugins.py               legacy plugin manager (used by `run`)
  storage.py               SQLite (messages, users, overrides, schedules, meta)
  config.py, logger.py, scheduler.py, events.py
modules/                   original synchronous modules (automod, autoreply, welcome,
                           nightmode, scheduler); still used by the legacy path and by
                           the framework through plugins/*
plugins/                   plugin packages: plugin.py (+ config.yml)
session_api/               async Python client for the sidecar
session-sidecar/          Node.js bridge around the session-web client
config/                    YAML configuration (templates and defaults)
scripts/                   setup, hygiene check, manual live-test helper
tests/                     offline test suite
```

## Two Session backends

| | Legacy (`run`, `send`, `poll`) | Sidecar (`run-web`) |
|---|---|---|
| Library | `session-python` 1.0.5 (Python) | `session-web` headless client (TypeScript, run by Node.js) |
| Groups v2 (`03…` IDs) | Not supported | Implemented in the client code; **not live-verified** |
| Runs plugins | Legacy modules via `core/plugins.py` | Plugin framework (`core/framework`) |
| Keys | `SESSION_MNEMONIC` read by the Python process | Stored in the sidecar's encrypted vault |
| Transport | Direct storage-node requests | Wisp relay (WebSocket) to storage nodes |

Both backends are kept. The sidecar path is the one intended for future development.

## Plugin framework

```
Session network ─▶ sidecar (SSE) ─▶ session_api.Session.subscribe()
                                        │ session_api.Event
                                        ▼
                    core/framework/runner.py  (maps to framework events)
                                        ▼
                             EventBus.emit(Event)
                       ┌────────────────┼────────────────┐
                       ▼                ▼                ▼
              plugin.handle_event   plugin.subscribe  legacy adapter
```

- **Dedup.** Every event carries an id; the bus remembers the last 2048 ids and drops repeats.
- **Own messages.** Outgoing messages are emitted as `message_sent` only, never as
  `message_received`. Plugins that react to incoming messages therefore cannot answer
  themselves.
- **Isolation.** Handler exceptions and timeouts are logged with the plugin name and reported as
  `plugin_error`. The bus continues with the next handler.
- **Lifecycle.** Plugins start in ascending `priority` order and stop in reverse.
- **Config changes.** `plugin enable/disable` writes an override to SQLite (`plugin:<name>`) and
  never edits `config/plugins.yml`. A running bot re-reads plugins on `SIGHUP`.

## Session-Web sidecar

```
session-sidecar/src/
  client.ts   opens the vault (Argon2id key derivation, XChaCha20-Poly1305 records; from
              session-web), loads or creates the account, starts the client with a Wisp transport
  events.ts   diffs client state after each change notification and emits SSE events
  server.ts   HTTP API on 127.0.0.1, bearer-token auth, request size limit
```

The sidecar imports session-web's TypeScript sources at runtime through `tsx`. session-web is
pinned to one commit in `package.json`; nothing from it is copied into this repository.

## Data flow for a message

1. The sidecar's session-web client polls storage nodes over the Wisp relay and decrypts
   messages.
2. `events.ts` sees the new message in the client state and emits an SSE `message` event.
3. `session_api` parses it into an `Event`; `runner.py` maps it to `message_received` (or
   `message_sent` for own messages) and emits it on the bus.
4. Plugins react. A reply goes through `context.send_message`, which calls
   `POST /v1/messages` on the sidecar. The sidecar stores the message locally and sends it
   asynchronously; the reply's `status` tells you whether it was accepted (`sending`, `sent`,
   `failed`). Delivery is not confirmed synchronously.

## Storage

One SQLite file, `data/bot.db`, shared by the legacy path, the framework and the plugins:

| Table | Content |
|---|---|
| `messages` | hashes of seen legacy messages (deduplication) |
| `users` | first-contact records for the welcome module |
| `module_overrides` | runtime enable/disable (`plugin:<name>` keys) |
| `scheduled_messages` | one-shot, interval and daily jobs |
| `meta` | small key/value data (e.g. `stats:received`) |

Access is serialised with a lock so that plugins running in worker threads can use it safely.

## Design decisions

- **Plugins never create Session clients.** They receive a `PluginContext` with the shared
  session facade.
- **No dynamic code from configuration.** YAML only sets values; plugin code is imported from
  `plugins/<name>/plugin.py` in the repository.
- **Secrets stay out of the Python process** on the sidecar path. Python needs the sidecar token
  only.
- **Offline first tests.** Everything that could touch the network is either mocked or reached
  through a local fake (see [TESTING.md](TESTING.md)).
