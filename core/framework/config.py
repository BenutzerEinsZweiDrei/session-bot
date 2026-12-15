"""Plugin configuration loading and validation.

Layout:
  config/plugins.yml          -> {plugins: {<name>: {enabled: true/false, ...}}}
  plugins/<name>/config.yml   -> per-plugin settings (optional)

Effective enablement: SQLite override (CLI enable/disable, key 'plugin:<name>')
beats plugins.yml, which beats the plugin's `default_enabled` class attribute.

Configuration files are never written by the framework; enable/disable state
lives in the database so user-edited YAML is never overwritten.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

logger = logging.getLogger("sessionbot.plugin.config")

BASE_DIR = Path(__file__).resolve().parent.parent.parent
PLUGINS_DIR = BASE_DIR / "plugins"
PLUGINS_CONFIG = BASE_DIR / "config" / "plugins.yml"


class PluginConfigError(Exception):
    """Raised when a plugin configuration is invalid."""


def load_yaml_file(path: Path) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise PluginConfigError(f"{path}: invalid YAML: {exc}") from exc
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise PluginConfigError(f"{path}: expected a mapping at the top level")
    return raw


INVALID_ENTRY_KEY = "_config_error"


def load_plugins_config(path: Optional[Path] = None) -> dict[str, dict[str, Any]]:
    """Return {plugin: settings}. Syntax errors in the file raise PluginConfigError
    (the file is unusable as a whole). A bad entry for one plugin is recorded under
    INVALID_ENTRY_KEY instead, so only that plugin fails to load."""
    path = path or PLUGINS_CONFIG
    if not path.exists():
        logger.info("no plugins.yml at %s; using defaults for all plugins", path)
        return {}
    raw = load_yaml_file(path)
    plugins = raw.get("plugins", {})
    if plugins is None:
        return {}
    if not isinstance(plugins, dict):
        raise PluginConfigError(f"{path}: 'plugins' must be a mapping of plugin names")
    result: dict[str, dict[str, Any]] = {}
    for name, entry in plugins.items():
        key = str(name)
        if entry is None:
            entry = {}
        if not isinstance(entry, dict):
            result[key] = {INVALID_ENTRY_KEY: f"{path}: plugin '{key}' must be a mapping, got {entry!r}"}
            continue
        if "enabled" in entry and not isinstance(entry["enabled"], bool):
            result[key] = {INVALID_ENTRY_KEY: f"{path}: plugin '{key}': 'enabled' must be true or false, got {entry['enabled']!r}"}
            continue
        result[key] = dict(entry)
    return result


def load_plugin_config(name: str, plugins_dir: Path = PLUGINS_DIR) -> dict[str, Any]:
    """Load plugins/<name>/config.yml; empty dict if the file does not exist."""
    path = plugins_dir / name / "config.yml"
    if not path.exists():
        return {}
    return load_yaml_file(path)


def merge_config(defaults: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(defaults)
    merged.update(override)
    return merged


def enabled_from_config(plugins_config: dict[str, dict[str, Any]], name: str, default: bool) -> bool:
    entry = plugins_config.get(name)
    if not entry:
        return default
    return bool(entry.get("enabled", default))


@dataclass
class LoadedPlugin:
    name: str
    path: Path
    plugin: Any = None
    error: Optional[str] = None
    config: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    loaded: bool = False
