# Installation

SessionBot runs on Linux and on Termux (Android, ARM64). The Python part is identical; the
Session-Web sidecar additionally needs Node.js and git.

## Requirements

| | Required | Needed for |
|---|---|---|
| Python | 3.10+ (tested with 3.14 on Termux; CI matrix 3.12 and 3.13, not yet run) | everything |
| pip / venv | yes | dependencies |
| Node.js | 18+ (tested with 24) | sidecar (`run-web`) |
| npm | comes with Node.js | sidecar dependencies |
| git | yes | `npm ci` fetches session-web from GitHub |
| Network | yes | sidecar dependencies, Session network at runtime |

The **plugin CLI** (`main.py plugins`, `plugin list`, …) works without Node.js and without any
Session account.

## Linux

```bash
git clone https://github.com/<you>/session-bot.git
cd session-bot
sh scripts/setup.sh              # creates .venv, installs Python and sidecar dependencies
# or, Python only:
sh scripts/setup.sh --no-node
```

Manual equivalent:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cd session-sidecar && npm ci && cd ..
```

Check the installation:

```bash
.venv/bin/python main.py plugins
cd session-sidecar && npm run check && cd ..     # TypeScript typecheck
```

## Termux / Android

Developed and checked on an ARM64 Android device with Termux (Python 3.14, Node.js 24, clang 21).
The components were installed step by step; `scripts/setup.sh` has not yet been run from a clean
Termux installation.

1. Install the base packages:

   ```bash
   pkg update && pkg upgrade -y
   pkg install -y python nodejs-lts git python-cryptography
   ```

2. **`cryptography` must come from the Termux package.** `pip install cryptography` tries to
   compile Rust/C code and usually fails on Termux. `setup.sh` installs `python-cryptography`
   and creates the venv with `--system-site-packages`, so the venv sees it.

3. Run the setup:

   ```bash
   git clone https://github.com/<you>/session-bot.git
   cd session-bot
   sh scripts/setup.sh
   ```

Termux-specific notes:

- **Shebang scripts do not run directly.** Termux has no `/usr/bin/env`. Some npm/pip
  executables (for example `tsc`, `vite`) fail with `not found`. Run them through `node` instead,
  for example `node node_modules/typescript/bin/tsc --noEmit -p .`. The project's `npm run check`
  already does this.
- **Node packages from git.** `session-sidecar/.npmrc` sets `allow-git=all` because some npm
  configurations block git dependencies by default.
- **Memory.** Compiling native code is slow and can run out of memory on a phone. SessionBot
  itself needs no compilation. Building the optional libsession-util interop oracle on Termux
  was not successful (see [LIMITATIONS.md](LIMITATIONS.md)).
- **Background execution.** Android may stop Termux when the screen is off. Use
  `termux-wake-lock` and check the battery optimisation setting for Termux, or run the bot on a
  server.

## Verifying a fresh install

```bash
.venv/bin/python main.py plugins                 # lists 8 plugins, no network needed
.venv/bin/python main.py test                    # config, database, library import
python -m unittest discover -s tests             # offline test suite (no account needed)
```

## Next steps

- Configure the bot: [CONFIGURATION.md](CONFIGURATION.md)
- Provide an account (recovery phrase or throwaway test account): [CONFIGURATION.md](CONFIGURATION.md#session-account)
- Start the bot: [OPERATION.md](OPERATION.md)

## Upgrading

Pull the new version, run `sh scripts/setup.sh` again (idempotent), and check the
[CHANGELOG](../CHANGELOG.md) for configuration changes.
