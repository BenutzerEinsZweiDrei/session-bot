# API reference

Two interfaces are documented here:

1. the **sidecar HTTP API** (Node.js, `session-sidecar`), used by the Python client and usable
   from any language;
2. the **Python client** `session_api` (asyncio), which wraps the HTTP API.

Both are local only. The sidecar listens on `127.0.0.1`, never on a public interface.

## Authentication

Every endpoint except `GET /health` requires:

```
Authorization: Bearer <token>
```

Token sources, in order: `SESSION_SIDECAR_TOKEN`, the file in `SESSION_SIDECAR_TOKEN_FILE`,
or `session-sidecar/data/token` (created with mode 0600 on first start). The token is never
logged; the sidecar logs only a SHA-256 fingerprint.

## HTTP endpoints

Base URL: `http://127.0.0.1:8797` (set with `SESSION_SIDECAR_PORT`).

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | no | `{"ok": true}` |
| POST | `/v1/connect` | yes | Load or create the account, start the client. Returns status. |
| POST | `/v1/disconnect` | yes | Stop the client. Returns status. |
| GET | `/v1/status` | yes | Status object (see below). |
| GET | `/v1/groups` | yes | Groups of the account (Groups v2, see [LIMITATIONS.md](LIMITATIONS.md#groups-v2)). |
| GET | `/v1/messages?conversation_id=…&limit=…` | yes | Messages of one conversation, newest last. `limit` default 100, maximum 500. |
| POST | `/v1/messages` | yes | Send a message. Body below. |
| GET | `/v1/contacts` | yes | Contacts (accepted direct conversations). |
| GET | `/v1/events` | yes | Server-sent events stream. |

### Status object

```json
{
  "connected": true,
  "net_status": "online",
  "session_id": "05…66 hex characters…",
  "account_created": false,
  "groups": 2,
  "sse_subscribers": 1
}
```

`net_status`: `starting`, `connecting`, `online`, `offline`, or `disconnected` when no client
is loaded.

### Send a message

```http
POST /v1/messages
Content-Type: application/json

{"conversation_id": "05…", "body": "Hello"}
```

Rules:

- `conversation_id`: 66 hexadecimal characters, starting with `05` (direct), `03` (group) or
  `00` (community).
- `body`: non-empty, at most 2000 characters.

Response `200`:

```json
{ "message": { "id": "…", "conversation_id": "05…", "author": "05…", "outgoing": true,
               "sent_at": 1797331153043, "received_at": 1797331153043, "kind": "visible",
               "body": "Hello", "status": "sending", "expires_at": null } }
```

**Delivery is asynchronous.** The sidecar stores the message locally and returns it with
`status: "sending"`. The outcome arrives later as an updated message (`sent` or `failed`) and as
an event. A `200` response does **not** mean the message reached the Session network.

### Event stream

```
GET /v1/events
Accept: text/event-stream
```

The stream starts with `retry: 3000` and `: connected`, then sends `data:` lines with JSON
objects and periodic `: hb` comments.

| `type` | Payload fields |
|---|---|
| `status` | `net_status` |
| `conversation` | `id`, `conversation_id`, `unread`, `active` |
| `message` | `conversation_id`, `message` (see the message fields in [PLUGINS.md](PLUGINS.md#events)) |

Events are derived from changes the Session-Web client reports. Messages that already existed
when the stream was opened are not replayed.

### Errors

```json
{ "error": { "code": 400, "message": "conversation_id must be a 66-character hex session or group id starting with 05/03/00" } }
```

| Status | Meaning |
|---|---|
| 400 | invalid request (validation message in `error.message`) |
| 401 | missing or wrong bearer token |
| 404 | unknown endpoint |
| 500 | internal error, including request bodies over 64 KB; see the sidecar log |
| 502 | the send could not be queued by the client |

## Python client: `session_api`

```python
import asyncio
from session_api import Session

async def main():
    async with Session() as s:                       # reads URL and token from the environment
        status = await s.connect()
        print(status.net_status, status.session_id)

        for contact in await s.get_contacts():
            print(contact.id, contact.name, contact.unread)

        msg = await s.send_message("05…", "Hello")  # returns Message, status "sending"

        def on_event(event):
            if event.type == "message":
                print(event.message.author, event.message.body)

        sub = await s.subscribe(on_event)            # reconnects automatically
        await asyncio.sleep(60)
        await sub.close()

asyncio.run(main())
```

### `Session(base_url=None, token=None, timeout=30.0)`

If `base_url` is omitted it is read from `SESSION_SIDECAR_URL` or built from
`SESSION_SIDECAR_PORT`. If `token` is omitted it is read from `SESSION_SIDECAR_TOKEN`, the token
file, or the default location. Use it as an async context manager or call `await close()`.

| Method | Returns | Notes |
|---|---|---|
| `connect()` | `Status` | loads or creates the account, starts the client |
| `disconnect()` | `Status` | |
| `get_status()` | `Status` | |
| `get_groups()` | `list[Group]` | |
| `get_messages(conversation_id, limit=100)` | `list[Message]` | |
| `send_message(conversation_id, text)` | `Message` | raises `BadRequestError` for empty text |
| `get_contacts()` | `list[Contact]` | |
| `subscribe(callback, *, reconnect=True)` | `Subscription` | callback may be sync or async; receives `Event` |

`subscribe` emits `Event("connected")` on each (re)connection and `Event("disconnected")` with a
reason when the stream drops. Reconnects back off from 1 s to 30 s. `Subscription.close()` stops
the task.

### Models

| Class | Fields |
|---|---|
| `Status` | `connected`, `net_status`, `session_id`, `account_created`, `groups`, `sse_subscribers` |
| `Message` | `id`, `conversation_id`, `author`, `outgoing`, `sent_at`, `received_at`, `kind`, `body`, `status`, `expires_at` |
| `Group` | `id`, `name`, `description`, `admin`, `member_count`, `members`, `invite_pending`, `kicked`, `destroyed`; property `is_group` |
| `GroupMember` | `session_id`, `name`, `admin` |
| `Contact` | `id`, `name`, `unread`, `last_activity` |
| `Event` | `type`, `raw`; properties `message`, `conversation_id`, `unread`, `net_status` |

All models are frozen dataclasses.

### Exceptions

| Exception | When |
|---|---|
| `SessionAPIError` | base class; has `status` and `code` |
| `SessionUnavailableError` | sidecar not reachable or timed out |
| `AuthenticationError` | 401, or no token configured |
| `BadRequestError` | 400, or invalid arguments caught on the client side |
| `NotFoundError` | 404 |
| `SidecarError` | 5xx or an invalid response |

## Compatibility

The API is versioned in the path (`/v1/`). Changes that break clients will move to `/v2/`.
Additive changes (new fields, new endpoints) stay in `/v1/`. Clients must ignore unknown fields.
