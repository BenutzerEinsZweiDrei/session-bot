# Security and privacy

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Report privately to the repository
owner through GitHub's private vulnerability reporting (Security tab → "Report a vulnerability").
If that is not available, contact the owner directly and state that the report is security
related. Include steps to reproduce, the affected version or commit, and the impact you expect.
You will get an acknowledgement, and the fix will be credited if you wish.

## What SessionBot protects

| Asset | Where it lives | Protection |
|---|---|---|
| Recovery phrase (mnemonic) | environment variable, or `config/secrets.yml` (ignored) | Never written to a log, never committed; the sidecar reads it only when the vault is empty |
| Sidecar vault (account keys) | `session-sidecar/data/vault.json` | Encrypted with XChaCha20-Poly1305; key derived with Argon2id from the vault password |
| Vault password | `SESSION_VAULT_PASSWORD`, or `data/vault.pw` (mode 0600) | Not committed, not logged |
| Sidecar bearer token | `SESSION_SIDECAR_TOKEN`, or `session-sidecar/data/token` (mode 0600) | Not committed, not logged; only a fingerprint is logged |
| Message history | sidecar vault and `data/bot.db` (legacy hashes) | Local only; never committed |
| Contact and group IDs | `config/*.yml`, local databases | Personal lists are git-ignored; templates are committed without IDs |

The sidecar creates its secret files with mode 0600 and its data directory with mode 0700. The
Python side creates `data/` and `data/bot.db` with the default umask of your shell; run
`chmod 700 data` after the first start. On Android/Termux, file-mode bits are only partly
enforced by the filesystem; keep the Termux home private.

## Network exposure

- The sidecar listens on `127.0.0.1` only. It refuses requests without a valid bearer token,
  except `/health`, which reveals only that the process is alive.
- Request bodies are limited to 64 KB. Message bodies are limited to 2000 characters.
- Outbound traffic goes to the Session network through the configured Wisp relays. The relays
  see the storage-node addresses and encrypted bytes, not message content.
- Do not expose the sidecar port through a reverse proxy, a container port mapping, or a tunnel.
  Anyone with the token can read conversations and send messages as your account.

## Authorization model (permissions)

`config/permissions.yml` assigns roles to session IDs. The check is an **internal bot
convention**. It is not a cryptographic proof of identity and it does not protect against an
attacker who can make the bot see a message from a listed ID. Use roles to gate convenience
features (for example `!status`), never to gate destructive or financial actions.

## Logging

- Tokens, mnemonics, vault passwords and recovery phrases are never logged.
- The bot's own full session ID is not logged; the first 8 characters are.
- Bundled plugins log event metadata and truncated IDs, not message text.
- Third-party plugins decide what they log. Review them before enabling.
- `data/bot.log` is not rotated and contains operational data such as conversation IDs. Delete it
  when you no longer need it.

## Data stored locally

| Data | Location | Retention |
|---|---|---|
| Account keys and encrypted messages (sidecar) | `session-sidecar/data/vault.json` | until you delete the vault |
| Legacy message hashes (deduplication) | `data/bot.db`, table `messages` | until you delete the database |
| First-contact records for welcome | `data/bot.db`, table `users` | until you delete the database |
| Scheduled messages | `data/bot.db`, table `scheduled_messages` | until you remove them |
| Logs | `data/bot.log` | no rotation |

## Repository safety

The repository is designed so that personal data cannot be committed by accident:

- `.gitignore` excludes `.env*`, vaults, tokens, passwords, databases, logs, `session-sidecar/data/`,
  personal configuration (`config/permissions.yml`, `config/groups.yml`), virtualenvs and
  `node_modules`.
- `scripts/check_repo_hygiene.py` fails when a tracked file has a forbidden name or contains a
  Session-ID-shaped string, a private key, a literal secret assignment or a recovery-phrase-like
  line. It runs locally and in CI.
- CI runs gitleaks on the full history.

These checks reduce risk; they cannot guarantee that no secret is ever committed. Treat the
recovery phrase as the most sensitive item and store it offline.

## If a secret is exposed

1. **Assume it is compromised.** Rotate it: restore a new Session account for a recovery phrase
   leak (a leaked recovery phrase gives full account control), change the vault password and
   recreate the vault, generate a new sidecar token.
2. Remove the secret from the current tree and from history. Rewriting history needs the
   owner's explicit decision and affects every clone.
3. Check the repository's commit history, forks and any CI logs.

## Privacy of contacts and messages

SessionBot is designed for **your own** account and for groups where you are an administrator or
member with consent. It does not provide tools for harvesting contacts or sending unsolicited
bulk messages. Respect the privacy of the people you message, and keep the local message store
protected.

## Dependencies

- session-python and httpx: Python packages, audited in CI with `pip-audit` (non-blocking).
- session-web: pinned to one git commit; GPL-3.0. Review the commit before updating the pin.
- npm packages of the sidecar: audited with `npm audit` (non-blocking).
