# Contributing to SessionBot

Thank you for considering a contribution. SessionBot handles messenger accounts and personal
data, so the rules below are strict on purpose.

## Ground rules

1. **Never commit secrets or personal data.** No recovery phrases, session IDs of real accounts,
   tokens, vault files, databases, logs or personal configuration. `scripts/check_repo_hygiene.py`
   and CI enforce this; do not work around them.
2. **Tests run offline.** A change must not require a Session account or network access to the
   Session network. Use the fakes described in [docs/TESTING.md](docs/TESTING.md).
3. **Keep the architecture.** The sidecar, `session_api` and the plugin framework are the main
   extension points. Do not add a second Session client inside plugins, and do not add dynamic
   code loading from configuration files.
4. **Document user-visible changes** in `CHANGELOG.md` under *Unreleased*.
5. **Be honest about verification.** If you could only test offline, say so in the pull request.
   Do not describe a feature as working against the live network without a live test log.

## Development setup

```bash
sh scripts/setup.sh                       # or: python3 -m venv .venv && pip install -r requirements-dev.txt
cd session-sidecar && npm ci && cd ..
```

Run the checks before you push:

```bash
python -m ruff check --select E9,F .
python -m unittest discover -s tests
python scripts/check_repo_hygiene.py
cd session-sidecar && npm run check
```

## Branches and commits

- `main` is always releasable. Work happens on topic branches:
  `feature/<short-name>`, `fix/<short-name>`, `docs/<short-name>`, `ci/<short-name>`.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/):
  `feat(plugins): add statistics flush interval`, `fix(sidecar): reject empty conversation id`,
  `docs: explain Termux setup`. Use the imperative mood, keep the subject under 72 characters.
- Rebase onto `main` before opening a pull request. Do not force-push a branch that others use.
- Do not rewrite the history of `main`.

## Pull requests

Use the pull request template. A good pull request:

- is small and focused on one change,
- includes tests for new behaviour and for each fixed bug,
- updates the documentation (README, `docs/`, `CHANGELOG.md`) when behaviour changes,
- passes all CI jobs,
- states what was verified and how (offline test, Termux test, live test).

## Coding guidelines

- Python 3.10+ syntax; type hints for public functions; `from __future__ import annotations` in
  new modules.
- asyncio for new code. Blocking work goes through `asyncio.to_thread`.
- Plugins must not log message text or full session IDs.
- Error messages should name the file, key or plugin and say what to do.
- Runtime messages (CLI output, logs, exceptions, default replies) are in English. Code comments
  and docstrings in older modules are still German; new ones should be English.

## Writing plugins

See [docs/PLUGINS.md](docs/PLUGINS.md). Plugins you want to publish should live in their own
repository and state their license.

## Licensing of contributions

The repository does not yet have a license. Contributions are accepted on the understanding that
the maintainer will choose a license for the project and that you agree to that license once it
is published.
