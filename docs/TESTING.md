# Testing

SessionBot's test suite runs **offline**. No test needs a Session account, a recovery phrase or
network access to the Session network. Tests that involve the sidecar start it locally with a
throwaway account and a relay address that is unreachable on purpose.

## Run the suites

```bash
# Python: all unit and integration tests (about 4 seconds)
python -m unittest discover -s tests -v

# Lint: syntax, undefined names, unused imports (the CI gate)
python -m ruff check --select E9,F .

# Repository hygiene: no secrets, personal data or local state in tracked files
python scripts/check_repo_hygiene.py

# TypeScript: the sidecar compiles without errors
cd session-sidecar && npm run check
```

Single test module or case:

```bash
python -m unittest tests.test_plugin_framework -v
python -m unittest tests.test_plugins_integration.TestCommandsPlugin.test_ping_and_help
```

The sidecar integration tests (`tests/test_session_api.py`) are skipped automatically when
`session-sidecar/node_modules` is missing. Run `npm ci` in `session-sidecar/` first.

## What the tests cover

| Module | Covers |
|---|---|
| `test_plugin_framework.py` (15) | discovery, enable/disable persistence, error isolation, multi-plugin dispatch, config validation and isolation, reload, shutdown and lifecycle events, duplicate events, permission roles, YAML pitfalls |
| `test_plugins_integration.py` (7) | every repository plugin loads; legacy autoreply answers; own messages do not trigger replies; `!ping`, `!status` with and without admin; statistics persistence |
| `test_session_api.py` (6) | the Python client against a real local sidecar: auth required, connect and status, empty lists, send validation, asynchronous send, event subscription |
| `test_session_library.py` (34) | `session-python` cryptography and protocol roundtrip with in-memory storage nodes: sender, timestamps, replies, attachments, typing, receipts, unsend, reactions, SOGS signing, proxy handling |
| `test_app_guards.py` (5) | the legacy pipeline end to end: no reply loops on own messages, reactions do not greet, automod does not delete other users' messages, deduplication |
| `test_filters.py`, `test_storage.py`, `test_quiet.py`, `test_scheduler.py`, `test_events_plugins.py` | legacy filters, SQLite storage, quiet hours, daily scheduling, event bus |

The `session-python` tests (`test_session_library.py`) use the **real** protocol code with fake
storage nodes. They prove that what the library sends can be received and decrypted by the
library. They do not prove that the live network accepts the messages. See
[LIMITATIONS.md](LIMITATIONS.md#verification-status).

## Test doubles

| Double | Used by | Replaces |
|---|---|---|
| `FakeStorageNodes` | `test_session_library.py`, `test_app_guards.py` | Session storage-node RPC, attachment server |
| `FakeSession` | `test_plugins_integration.py` | `session_api.Session` for plugins |
| local sidecar + unreachable relay (`ws://127.0.0.1:9/wisp/`) | `test_session_api.py` | the Session network |
| `tempfile` directories and databases | all | the user's data directory |

No test writes to `data/` or to the sidecar's `data/` directory.

## Continuous integration

The workflow in `.github/workflows/ci.yml` runs on every push and pull request:

| Job | Steps |
|---|---|
| `python` (Python 3.12, 3.13) | install dependencies, lint, compile check, import check, unit and integration tests |
| `sidecar` (Node.js 22) | `npm ci`, TypeScript typecheck |
| `hygiene` | repository hygiene check, secret scan with gitleaks |
| `audit` | `pip-audit` and `npm audit` (reported, does not block) |

CI never uses real accounts, recovery phrases or the Session network.

## Termux and Android

GitHub-hosted runners are Linux. **Termux is not tested in CI.** Termux compatibility is
checked manually on the target device before a release. The checklist for a release:

1. `sh scripts/setup.sh` completes on a clean Termux installation.
2. `python -m unittest discover -s tests` passes.
3. `npm run check` passes in `session-sidecar/` (this uses `node` directly, because `tsc` does
   not run through its shebang on Termux).
4. `python main.py plugins` lists all plugins.
5. `python main.py run-web` starts against a local sidecar with `SESSION_RELAYS` pointing to an
   unreachable address, and shuts down on Ctrl+C.

Record the device, Android version and Termux/Python/Node versions in the release notes.

## Writing new tests

- Use `tempfile` for databases and plugin directories.
- Use `FakeSession` (see `test_plugins_integration.py`) rather than the real client.
- Never put real session IDs, recovery phrases or tokens in a test. Use the form
  `"05" + "ab" * 32` for IDs; the hygiene check accepts repeated-character patterns.
- Mark tests that need a real network with a clear name and skip them unless an explicit
  environment variable is set. None exist in this version.
