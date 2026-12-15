# session-sidecar

A local HTTP bridge between the SessionBot Python process and the
[session-web](https://github.com/portbuster1337/session-web) headless Session client.

- Listens on `127.0.0.1` only (default port `8797`).
- Every endpoint except `/health` requires a bearer token.
- Keeps the Session account in an encrypted local vault (`data/vault.json`).
- session-web is used unchanged as a git dependency, pinned to commit `cca59ffef5c33505198629cb833fb516a50f6309`
  in `package.json`. Nothing is copied from it.

The complete HTTP API is documented in [../docs/API.md](../docs/API.md).

## Requirements

- Node.js 18 or newer (tested with 24 on Linux and Termux)
- git (npm fetches session-web from GitHub)
- Network access to GitHub on the first `npm ci`, and to the Session network at runtime

## Install and start

```bash
npm ci                 # uses package-lock.json; `.npmrc` allows the git dependency
npm start              # starts the server (tsx runs the TypeScript sources)
```

The first start needs an account. Choose one:

```bash
# restore your account from its 13-word recovery phrase (read only if the vault is empty)
SESSION_MNEMONIC="word1 … word13" npm start

# or create a throwaway test account with no recovery phrase (tests only)
SESSION_SIDECAR_CREATE_ACCOUNT=1 npm start
```

Recovery phrases must never be written into files in this repository. Pass them through the
environment for one start, then unset them.

## Files created at runtime

All in `data/` (ignored by git, created with mode 0700):

| File | Mode | Content |
|---|---|---|
| `vault.json` | 0600 | encrypted account records |
| `vault.pw` | 0600 | vault password, only if `SESSION_VAULT_PASSWORD` is not set |
| `token` | 0600 | bearer token for the HTTP API |

Back up `vault.json` together with the vault password. Losing the password means losing the vault.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `SESSION_SIDECAR_PORT` | `8797` | HTTP port |
| `SESSION_SIDECAR_DATA` | `./data` | data directory |
| `SESSION_SIDECAR_TOKEN` | token file | fixed bearer token |
| `SESSION_VAULT_PASSWORD` | generated | vault encryption password |
| `SESSION_MNEMONIC` | – | restore an account when the vault is empty |
| `SESSION_MNEMONIC_DISPLAY_NAME` | – | display name for a new or restored account |
| `SESSION_SIDECAR_CREATE_ACCOUNT` | `0` | `1` allows a throwaway account |
| `SESSION_RELAYS` | public Session-Web relays | comma-separated Wisp relay URLs |
| `SESSION_SIDECAR_FAST_KDF` | `0` | weak key derivation for tests only |

## Checks

```bash
npm run check          # TypeScript typecheck (runs tsc through node, which works on Termux)
```

The Python integration tests in `../tests/test_session_api.py` start this sidecar with a
throwaway account and an unreachable relay, so they never reach the Session network.

## Limitations

- Sending returns before delivery is confirmed. Watch the message `status`.
- Groups v2 code comes from session-web and has not been verified against the live network by
  this project. See [../docs/LIMITATIONS.md](../docs/LIMITATIONS.md).
- session-web is GPL-3.0; see the licensing note in `../docs/LIMITATIONS.md`.
