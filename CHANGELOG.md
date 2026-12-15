# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/) with the pre-1.0 caveat that minor versions may
contain breaking changes.

## [Unreleased]

## [0.1.0] - 2026-12-15

First tagged version. Early development: verified offline, not yet verified against the live
Session network.

### Added

- Plugin framework (`core/framework`): event bus with deduplication, error isolation and
  timeouts; plugin manager with discovery, enable/disable, validation, reload and ordered
  start/stop; `BasePlugin` interface; `PluginContext`.
- CLI commands `plugins`, `plugin list|info|enable|disable|reload`, and `run-web`.
- Plugins: `autoreply`, `automod`, `welcome`, `nightmode`, `scheduler` (adapters for the existing
  modules), `commands`, `statistics` (disabled by default), `example_logger`.
- Internal role model (`owner`, `admin`, `trusted`, `user`, `blocked`) configured by session ID.
- Session-Web sidecar (`session-sidecar/`): Node.js bridge around the session-web headless
  client, with an encrypted vault, bearer-token authentication, HTTP API and server-sent events.
- Async Python client `session_api` with typed models and auto-reconnecting event subscription.
- Legacy session-python transport (`run`, `send`, `poll`) and its modules.
- SQLite storage shared by all components, with thread-safe access.
- Offline test suite (93 tests), repository hygiene check, `scripts/setup.sh` for Linux and Termux.
- Documentation: installation, configuration, operation, CLI, plugins, API, architecture,
  testing, limitations, security.
- GitHub Actions workflow: Python tests on 3.12 and 3.13, lint, sidecar typecheck, hygiene and
  secret scanning, dependency audits.

### Changed

- All runtime messages are in English: CLI help and output, log messages, exception texts and the
  default replies in `config/autoreply.yml` and `config/welcome.yml`. Code comments and docstrings
  in older modules are unchanged.

### Security

- No secrets or personal data are tracked in the repository. Local test artifacts (a throwaway
  sidecar vault and token, and a log with throwaway session IDs) were removed from the working
  tree before the first commit and never committed.

### Known issues

See [docs/LIMITATIONS.md](docs/LIMITATIONS.md). Most important: Groups v2 is not verified against
the live network, and there is no license yet.
