# Plugin development guide

A plugin is a directory under `plugins/` with a `plugin.py` that defines a class `Plugin`.
Plugins receive events, react to them, and send messages through the framework. They never
create Session clients or read account secrets.

## Minimal plugin

`plugins/hello/plugin.py`:

```python
from core.framework import BasePlugin, Event


class Plugin(BasePlugin):
    name = "hello"
    description = "Answers 'ping' with 'pong'"
    version = "1.0.0"
    default_config = {"reply": "pong"}

    async def handle_event(self, event: Event) -> None:
        if event.type != "message_received":
            return
        if (event.body or "").strip().lower() != "ping":
            return
        conversation = event.conversation_id
        if conversation:
            await self.context.send_message(conversation, self.context.config["reply"])
```

Create an empty `plugins/hello/__init__.py` as well. Then:

```bash
.venv/bin/python main.py plugin list        # "hello" appears as loaded
.venv/bin/python main.py plugin info hello
```

Enable it in `config/plugins.yml` (new plugins are enabled by default unless the class sets
`default_enabled = False`):

```yaml
plugins:
  hello:
    enabled: true
```

## Directory layout

```
plugins/hello/
  __init__.py        empty
  plugin.py          class Plugin(BasePlugin)  -- required
  config.yml         optional defaults file; values override default_config
```

## The plugin interface

Every plugin inherits `core.framework.BasePlugin`:

| Member | Called | Purpose |
|---|---|---|
| `name`, `description`, `version` | at load | shown by `plugin list` / `plugin info`. `name` defaults to the directory name. |
| `default_enabled` | at load | `True` by default. Set `False` for opt-in plugins. |
| `default_config` | at load | dict of defaults, merged with `plugins/<name>/config.yml`. |
| `priority` | start/stop | lower numbers start first and stop last. Default 100. |
| `setup(context)` | once, at load | store the context, register subscriptions, create objects. May be sync or async. Call `super().setup(context)`. |
| `start()` | when the bot starts | start background tasks (`asyncio.create_task`). Sync or async. |
| `stop()` | when the bot stops or the plugin is reloaded | cancel tasks, flush state. Sync or async. |
| `handle_event(event)` | for every bus event | the main entry point. Async. |
| `on_<event_type>(event)` | from the default `handle_event` | optional per-event methods, for example `on_message_received`. |
| `validate_config(config)` | at load | return the (possibly normalised) config dict, or raise `ValueError` with a message for the user. |

A plugin that raises in `setup`, `start`, `validate_config` or `handle_event` is marked
`error`. The other plugins keep running. The error text is available with `plugin info NAME`.

## Events

| Event | When | `event.data` |
|---|---|---|
| `message` | every new message, incoming or own | `message`, `conversation_id` |
| `message_received` | incoming message only | `message`, `conversation_id` |
| `message_sent` | own outgoing message only | `message`, `conversation_id` |
| `connected` | sidecar connection established | `{}` |
| `disconnected` | sidecar event stream lost (the client reconnects) | `reason` |
| `status_changed` | network status changed | `net_status` |
| `plugin_started`, `plugin_stopped` | a plugin changed state | `name` |
| `plugin_error` | a plugin failed | `plugin`, `error` |

`message` payload (`event.message`), as delivered by the sidecar:

| Key | Type | Meaning |
|---|---|---|
| `id` | str | message id |
| `conversation_id` | str | the conversation: the sender's ID for direct messages |
| `author` | str | the sender's session ID |
| `outgoing` | bool | true for own messages |
| `sent_at`, `received_at` | int | Unix time in milliseconds |
| `kind` | str | `visible`, `call`, `group-invite`, … |
| `body` | str or null | text |
| `status` | str or null | `sending`, `sent`, `failed`, `read` |
| `expires_at` | int or null | disappearing-message deadline |

Helper properties on `Event`: `event.message`, `event.conversation_id`, `event.author`,
`event.body`.

**Rules for handling events**

- Subscribe to **one** of the two entry points: either `handle_event` (which receives every
  event) or `context.subscribe(...)` in `setup`. Not both, or you will process an event twice.
- React to `message_received`, not to `message`, unless you need both. A bot that answers every
  `message` would answer its own replies.
- Do not assume ordering across different events. Handlers of one event run in subscription
  order; the bus waits for each handler before calling the next.
- Handlers have a timeout (10 seconds by default). Long work belongs in a background task
  started from `start()`, or in `await self.context.run_blocking(fn, ...)`.

## The context

`setup(context)` receives a `PluginContext`:

| Attribute / method | Description |
|---|---|
| `name` | the plugin name |
| `config` | effective configuration (defaults + file + `validate_config`) |
| `logger` | `logging.Logger` named `sessionbot.plugin.<name>` |
| `storage` | the shared SQLite `Storage` (see below) |
| `permissions` | `PermissionManager` (see below) |
| `session` | the session facade (`session_api.Session`); may be `None` in CLI tools |
| `plugin_dir` | path of the plugin directory |
| `await send_message(conversation_id, body)` | send a direct message through the sidecar; returns the stored message |
| `await run_blocking(func, *args)` | run blocking code in a worker thread |
| `subscribe(event_type, handler)` | register a sync or async handler for one event type |
| `await emit(event)` | publish a custom event on the bus |

Use `context.session` only for operations that the context does not wrap. Plugins must not
construct their own `session_api.Session` or any Session client.

### Storage

`context.storage` is the shared SQLite store. Useful methods:

```python
storage.get_meta(key) / storage.set_meta(key, value)     # small key/value data
storage.is_known_user(session_id) / storage.mark_user_seen(session_id, welcomed=True)
storage.add_scheduled(...) / storage.list_scheduled() / storage.remove_scheduled(id)
```

Store your own data under a prefix, for example `"hello:count"`. Access is thread-safe.

### Permissions

```python
if context.permissions.has(event.author, "admin"):
    ...
context.permissions.require(event.author, "trusted")    # raises PermissionDenied
context.permissions.role(event.author)                  # "owner" | "admin" | ... | "user"
```

Roles come from `config/permissions.yml`. They are an internal convention, not an
authenticated identity. Use them to gate convenience features, not to protect sensitive
operations. See [SECURITY.md](../SECURITY.md).

## Configuration

`default_config` provides values, `config.yml` overrides them, and `validate_config` decides
whether the result is acceptable:

```python
class Plugin(BasePlugin):
    default_config = {"max_length": 200}

    def validate_config(self, config):
        value = config.get("max_length")
        if not isinstance(value, int) or value < 1:
            raise ValueError("'max_length' must be a positive integer")
        return config
```

Keep configuration keys documented in the plugin's `description` and in the plugin's README if
it has one. Never read secrets from plugin configuration.

## Testing a plugin offline

Use a temporary plugin directory, a temporary database and a fake session. Nothing touches the
network:

```python
import asyncio, tempfile
from pathlib import Path
from core.framework import Event, PluginManager
from core.storage import Storage

HELLO_PLUGIN = """
from core.framework import BasePlugin, Event


class Plugin(BasePlugin):
    name = "hello"
    default_config = {"reply": "pong"}

    async def handle_event(self, event: Event) -> None:
        if event.type != "message_received":
            return
        if (event.body or "").strip().lower() != "ping":
            return
        if event.conversation_id:
            await self.context.send_message(event.conversation_id, self.context.config["reply"])
"""


class FakeSession:
    def __init__(self):
        self.sent = []

    async def send_message(self, conversation_id, text):
        self.sent.append((conversation_id, text))
        return {"conversation_id": conversation_id, "body": text}


def test_hello_replies_to_ping():
    tmp = Path(tempfile.mkdtemp())
    (tmp / "plugins" / "hello").mkdir(parents=True)
    (tmp / "plugins" / "hello" / "__init__.py").write_text("")
    (tmp / "plugins" / "hello" / "plugin.py").write_text(HELLO_PLUGIN)
    storage = Storage(tmp / "test.db")
    session = FakeSession()
    mgr = PluginManager(storage, session=session,
                        plugins_dir=tmp / "plugins", config_path=tmp / "plugins.yml")

    async def run():
        await mgr.load_all()
        await mgr.start_all()
        await mgr.bus.emit(Event("message_received", {
            "message": {"id": "1", "conversation_id": "05" + "ab" * 32, "author": "05" + "cd" * 32,
                        "outgoing": False, "sent_at": 1, "received_at": 2, "kind": "visible",
                        "body": "ping", "status": None, "expires_at": None},
            "conversation_id": "05" + "ab" * 32}))
        await mgr.stop_all()

    asyncio.run(run())
    storage.close()
    assert session.sent == [("05" + "ab" * 32, "pong")]
```

The repository's `tests/test_plugins_integration.py` contains complete examples of this pattern.

## Checklist before you share a plugin

- [ ] Subscribes to one entry point only
- [ ] Ignores own messages (`message_sent`, `outgoing`)
- [ ] Does not log message text or session IDs in full
- [ ] `validate_config` rejects invalid values with a useful message
- [ ] `stop()` cancels every task it started
- [ ] Blocking calls go through `run_blocking`
- [ ] Offline test added
- [ ] `python scripts/check_repo_hygiene.py` passes (no secrets, no personal data)

## Bundled plugins

| Plugin | Default | Summary |
|---|---|---|
| `autoreply` | on | keyword or regex replies (legacy module, settings in `config/autoreply.yml`) |
| `automod` | on | flood, repeat and keyword checks, warning by direct message (legacy, `config/automod.yml`) |
| `welcome` | on | one greeting per new sender (legacy, `config/welcome.yml`) |
| `nightmode` | on | quiet hours; suppresses autoreplies, optional away message (legacy, `config/nightmode.yml`) |
| `scheduler` | on | scheduled messages from SQLite; ticks every 5 seconds (legacy, `config/scheduler.yml`) |
| `commands` | on | `!help`, `!ping`, `!status` (admin only); prefix in `plugins/commands/config.yml` |
| `statistics` | **off** | counts incoming and sent messages, writes totals to SQLite every `flush_seconds` |
| `example_logger` | on | logs selected events (metadata only); reference implementation |

The legacy adapters (`autoreply`, `automod`, `welcome`, `nightmode`, `scheduler`) run the
original synchronous modules from `modules/` through `core/framework/legacy.py`. Their
configuration files are in `config/`, not in `plugins/<name>/`.
