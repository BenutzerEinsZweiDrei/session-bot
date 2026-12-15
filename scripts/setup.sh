#!/usr/bin/env sh
# SessionBot setup: creates a virtualenv, installs Python dependencies and the
# Node.js dependencies of the session-sidecar. Works on Linux and Termux.
#
#   sh scripts/setup.sh            # full setup
#   sh scripts/setup.sh --no-node  # Python only (legacy session-python path)
#
# It never creates config files with secrets and never prompts for a mnemonic.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
WITH_NODE=1
[ "${1:-}" = "--no-node" ] && WITH_NODE=0

TERMUX=0
case "${PREFIX:-}" in *com.termux*) TERMUX=1 ;; esac

say() { printf '==> %s\n' "$*"; }

if [ "$TERMUX" -eq 1 ]; then
    say "Termux detected"
    command -v python3 >/dev/null 2>&1 || { echo "Install Python first: pkg install python"; exit 1; }
    # cryptography (needed by session-python) does not build from pip on Termux;
    # the Termux package provides a prebuilt one that the venv can see.
    python3 -c "import cryptography" 2>/dev/null || { say "installing python-cryptography via pkg"; pkg install -y python-cryptography; }
    VENV_ARGS="--system-site-packages"
else
    VENV_ARGS=""
fi

if [ ! -d "$ROOT/.venv" ]; then
    say "creating virtualenv in .venv"
    # shellcheck disable=SC2086
    python3 -m venv $VENV_ARGS "$ROOT/.venv"
fi
. "$ROOT/.venv/bin/activate"

say "installing Python dependencies"
python -m pip install --upgrade pip >/dev/null
python -m pip install -r "$ROOT/requirements.txt"

if [ "$WITH_NODE" -eq 1 ]; then
    if command -v npm >/dev/null 2>&1; then
        say "installing session-sidecar dependencies (session-web is fetched from GitHub)"
        (cd "$ROOT/session-sidecar" && npm ci --no-audit --no-fund)
    else
        echo "npm not found: install Node.js (Termux: pkg install nodejs-lts) or re-run with --no-node"
        exit 1
    fi
fi

mkdir -p "$ROOT/data" && chmod 700 "$ROOT/data"
say "done. Next steps: see docs/CONFIGURATION.md and README.md (Quick start)."
