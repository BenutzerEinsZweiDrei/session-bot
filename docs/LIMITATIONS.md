# Known limitations

Read this before you run SessionBot with a real account. The project is at version 0.1.0.

## Verification status

| Area | Status |
|---|---|
| Plugin framework (bus, lifecycle, isolation, permissions, config) | Verified offline by tests |
| CLI for plugins, scheduler, overrides | Verified offline (CLI executed) |
| Sidecar HTTP API and Python client | Verified with a local sidecar and an unreachable relay |
| Sidecar against the Session network | **Not verified** – no live test has been run |
| session-python transport (direct messages) | Verified offline with real crypto and fake storage nodes; one read-only live check of storage nodes |
| Session-Web Groups v2 code | Present in the upstream client; **not verified live** |
| Groups v2 interoperability with libsession-util | **Not verified.** The interop oracle could not be built on Termux |
| Termux installation | Components verified manually on one ARM64 device; `scripts/setup.sh` not yet run from a clean installation; not in CI |

Nothing in this repository has been sent to the Session network by automated tests.

## Groups v2

- The **legacy path** (`run`, session-python) does not support groups. It cannot list groups,
  receive group messages, or send to them.
- The **sidecar path** (`run-web`) inherits group support from session-web. That support is
  implemented in the upstream code, but it has not been run against the live network by this
  project. Treat it as unverified.
- Group IDs (`03…`) are accepted by the sidecar's send endpoint. Delivery to groups is
  unverified.
- Membership changes, invitations and removals are **not forwarded** to plugins. The sidecar's
  event stream carries only messages, conversation counters and network status.

## Moderation

- `automod` warns the sender by direct message. It does **not** delete messages from other users.
  Session's unsend protocol only allows a sender to delete their own messages, and the bot does
  not have admin rights in groups. An earlier version attempted deletion and was removed.
- `automod` relies on the sender ID. Anyone who can write from an ID you listed as trusted is
  trusted. See the permissions section of [SECURITY.md](../SECURITY.md).
- Flood and repeat detection are in-memory and reset on restart.

## Messaging behaviour

- **Sends are asynchronous.** The sidecar returns `status: "sending"` before the message reaches
  the network. Failures show up later. Plugins that need confirmation must watch for the status
  change.
- **No reply quoting.** The API does not expose quoted replies (session-python does not send
  them; session-web has the feature in its own client only).
- **No message editing.** Not provided by the protocol libraries used here.
- **Direct-message attachments** are handled only by the legacy path and are not exposed in the
  framework's message model.
- **Own messages** arrive as `message_sent` (sidecar path). The legacy path filters its own
  synchronisation copies. Both paths are covered by tests, but not by live tests.

## Plugins

- Plugins run in one Python process. A plugin that blocks the event loop slows the whole bot.
  Handlers time out after 10 seconds; blocking code must use `run_blocking`.
- Legacy modules run in worker threads through an adapter. This is a compatibility layer; new
  plugins should use the asynchronous API.
- `plugin enable/disable` does not change a running bot until `SIGHUP` or a restart.
- Plugins are trusted code. They run with the bot's privileges. Install only plugins you have
  read.
- `commands` and `statistics` are basic. There is no command history or statistics export.

## Legacy code

- `core/commands.py` is an empty placeholder from the original project layout.
- `run`, `poll`, `send` and `groups` use the session-python path and inherit its limits.
- Two enable/disable switches exist: `enable/disable MODULE` for the legacy path and
  `plugin enable/disable NAME` for the framework. They use different SQLite keys and do not affect
  each other.

## Platform

- **Termux:** shebang-based npm/pip tools do not run directly (use `node node_modules/…`).
  Compiling native code is not practical on the device. The optional libsession-util oracle
  build for interop tests failed with a CMake toolchain detection problem and a generated
  protobuf version mismatch; it is not part of the product.
- **Background running on Android** depends on battery settings and Termux wake locks.
- **Python 3.10 and 3.11** are not in the CI matrix.
- **Logs** are written to `data/bot.log` without rotation.

## Security-relevant

- The sidecar's vault password is stored in `data/vault.pw` if you do not set
  `SESSION_VAULT_PASSWORD`. That protects the vault against casual reading, not against someone
  who has full access to the account. See [SECURITY.md](../SECURITY.md).
- The sidecar's token is a single shared secret. Anyone who can read the token file can control
  the sidecar.
- Storage-node connections in session-python skip TLS certificate verification. This is inherited
  from that library and noted in its analysis document.

## Licensing

- SessionBot has **no license yet**. Until the author chooses one, the code is all-rights-reserved.
- The sidecar depends on **session-web**, which is **GPL-3.0**. Distributing a build that includes
  session-web (for example a container image or a release archive containing `node_modules`)
  means distributing GPL-3.0 code, which affects the license you can choose for SessionBot.
  Choose the project license with this in mind.
- session-python's license should be checked before redistribution.

## Not provided

- A web UI, a database migration tool, a container image, or a package on PyPI or npm.
- Multi-account operation in one bot process.
- Backups or restore tooling for the vault.
