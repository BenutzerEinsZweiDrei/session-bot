"""Plugin manager: discovery, loading, lifecycle, enable/disable, reload.

Plugins live in plugins/<name>/plugin.py (or <plugins_dir>/<name>/plugin.py).
Each plugin module must expose a `Plugin` class deriving from BasePlugin
(or exactly one BasePlugin subclass).

Enabled state resolution (highest wins):
  1. storage override (CLI `plugin enable/disable`, key 'plugin:<name>')
  2. config/plugins.yml entry
  3. plugin's `default_enabled` class attribute (default True)
"""
from __future__ import annotations

import asyncio
import importlib.util
import inspect
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from core.framework.base import BasePlugin
from core.framework.config import (
    INVALID_ENTRY_KEY,
    PLUGINS_CONFIG,
    PLUGINS_DIR,
    PluginConfigError,
    load_plugin_config,
    load_plugins_config,
    merge_config,
)
from core.framework.context import PluginContext
from core.framework.events import (
    EVENT_PLUGIN_ERROR,
    EVENT_PLUGIN_STARTED,
    EVENT_PLUGIN_STOPPED,
    Event,
    EventBus,
)
from core.framework.permissions import PermissionManager

logger = logging.getLogger("sessionbot.plugins")


@dataclass
class PluginRecord:
    name: str
    path: Path
    plugin: Optional[BasePlugin] = None
    state: str = "discovered"  # discovered | loaded | running | stopped | error | disabled
    enabled: bool = True
    last_error: Optional[str] = None
    config: dict[str, Any] = field(default_factory=dict)


def _override_key(name: str) -> str:
    return f"plugin:{name}"


class PluginManager:
    def __init__(
        self,
        storage: Any,
        *,
        bus: Optional[EventBus] = None,
        session: Any = None,
        permissions: Optional[PermissionManager] = None,
        plugins_dir: Path | str = PLUGINS_DIR,
        config_path: Path | str = PLUGINS_CONFIG,
        logger_: Optional[logging.Logger] = None,
    ) -> None:
        self.storage = storage
        self.bus = bus or EventBus()
        self.session = session
        self.permissions = permissions or PermissionManager()
        self.plugins_dir = Path(plugins_dir)
        self.config_path = Path(config_path)
        self.log = logger_ or logger
        self.records: dict[str, PluginRecord] = {}
        self.bus.error_hook = self._on_plugin_error
        self._emitting_error = False

    # ------------------------------------------------------------------ loading
    def discover(self) -> list[str]:
        if not self.plugins_dir.is_dir():
            return []
        return sorted(
            p.name for p in self.plugins_dir.iterdir()
            if p.is_dir() and (p / "plugin.py").is_file() and not p.name.startswith(("_", "."))
        )

    async def load_all(self) -> None:
        plugins_config = load_plugins_config(self.config_path)
        for name in self.discover():
            await self.load_plugin(name, plugins_config=plugins_config)

    async def load_plugin(self, name: str, plugins_config: Optional[dict] = None) -> PluginRecord:
        record = PluginRecord(name=name, path=self.plugins_dir / name)
        self.records[name] = record
        try:
            plugins_config = plugins_config if plugins_config is not None else load_plugins_config(self.config_path)
            override = self._get_override(name)
            invalid = plugins_config.get(name, {}).get(INVALID_ENTRY_KEY)
            if invalid:
                raise PluginConfigError(invalid)
            plugin_cls = self._import_plugin_class(name)
            plugin = plugin_cls()
            plugin.name = getattr(plugin_cls, "name", None) or name

            raw_config = load_plugin_config(name, self.plugins_dir)
            merged = merge_config(getattr(plugin, "default_config", {}), raw_config)
            validate = getattr(plugin, "validate_config", None)
            config = validate(dict(merged)) if callable(validate) else merged
            if not isinstance(config, dict):
                raise PluginConfigError(f"validate_config() for plugin '{name}' returned {type(config).__name__}, expected dict")

            default_enabled = bool(getattr(plugin, "default_enabled", True))
            yaml_enabled = bool(plugins_config.get(name, {}).get("enabled", default_enabled))
            enabled = override if override is not None else yaml_enabled

            record.plugin = plugin
            record.config = config
            record.enabled = enabled
            record.state = "loaded" if enabled else "disabled"

            context = PluginContext(
                name=name,
                bus=self.bus,
                storage=self.storage,
                config=config,
                permissions=self.permissions,
                logger=logging.getLogger(f"sessionbot.plugin.{name}"),
                session=self.session,
                plugin_dir=record.path,
            )
            await self._maybe_await(plugin.setup(context))
            self.bus.subscribe("*", self._make_dispatcher(name, plugin), owner=name)
            self.log.info("plugin %s loaded (enabled=%s)", name, enabled)
        except Exception as exc:  # noqa: BLE001 - one broken plugin must not kill the rest
            record.state = "error"
            record.enabled = False
            record.last_error = f"{type(exc).__name__}: {exc}"
            self.log.error("plugin %s failed to load: %s", name, record.last_error)
        return record

    def _make_dispatcher(self, name: str, plugin: BasePlugin):
        handler = getattr(plugin, "handle_event", None)

        async def dispatch(event: Event) -> None:
            if event.type.startswith("plugin_"):
                # lifecycle events are not fed back into handle_event()
                return
            try:
                await self._maybe_await(handler(event))
            except Exception as exc:  # noqa: BLE001
                self._note_plugin_error(name, exc)

        return dispatch

    def _note_plugin_error(self, name: str, exc: BaseException) -> None:
        record = self.records.get(name)
        if record is not None:
            record.last_error = f"{type(exc).__name__}: {exc}"
        logger.error("plugin %s handler failed: %s", name, record.last_error if record else exc)
        self._schedule_error_emit(name, exc)

    def _schedule_error_emit(self, name: str, exc: BaseException) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(self._emit_plugin_error(name, exc))

    def _import_plugin_class(self, name: str) -> type[BasePlugin]:
        plugin_file = self.plugins_dir / name / "plugin.py"
        module_name = f"sessionbot_user_plugin_{name}_{abs(hash(str(plugin_file.resolve())))}"
        for mod in [m for m in list(sys.modules) if m == module_name]:
            del sys.modules[mod]
        spec = importlib.util.spec_from_file_location(module_name, plugin_file)
        if spec is None or spec.loader is None:
            raise PluginConfigError(f"cannot import plugin at {plugin_file}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)

        candidate = getattr(module, "Plugin", None)
        if candidate is None:
            classes = [
                obj for obj in vars(module).values()
                if isinstance(obj, type) and issubclass(obj, BasePlugin) and obj is not BasePlugin
            ]
            if len(classes) == 1:
                candidate = classes[0]
        if not (isinstance(candidate, type) and issubclass(candidate, BasePlugin)):
            raise PluginConfigError(f"plugin {name}: no BasePlugin subclass named 'Plugin' found in {plugin_file}")
        return candidate

    # --------------------------------------------------------------- lifecycle
    async def start_all(self) -> None:
        for record in sorted(self.records.values(), key=lambda r: (getattr(r.plugin, "priority", 100), r.name)):
            if record.plugin is None:
                continue
            if not record.enabled:
                record.state = "disabled"
                continue
            await self.start_plugin(record.name)

    async def stop_all(self) -> None:
        for record in sorted(self.records.values(), key=lambda r: (getattr(r.plugin, "priority", 100) if r.plugin else 100), reverse=True):
            await self.stop_plugin(record.name)

    async def start_plugin(self, name: str) -> bool:
        record = self.records.get(name)
        if record is None or record.plugin is None:
            self.log.error("cannot start unknown or broken plugin %s", name)
            return False
        if record.state == "running":
            return True
        try:
            await self._maybe_await(record.plugin.start())
            record.state = "running"
            record.last_error = None
            await self.bus.emit(Event(EVENT_PLUGIN_STARTED, {"name": name}, source="framework"))
            self.log.info("plugin %s started", name)
            return True
        except Exception as exc:  # noqa: BLE001
            record.state = "error"
            record.last_error = f"{type(exc).__name__}: {exc}"
            self.log.error("plugin %s failed to start: %s", name, record.last_error)
            await self._emit_plugin_error(name, exc)
            return False

    async def stop_plugin(self, name: str) -> bool:
        record = self.records.get(name)
        if record is None:
            return False
        if record.state not in ("running", "loaded", "error") or record.plugin is None:
            return True
        try:
            await self._maybe_await(record.plugin.stop())
        except Exception as exc:  # noqa: BLE001
            self.log.error("plugin %s failed to stop: %s", name, exc)
            record.last_error = f"{type(exc).__name__}: {exc}"
        finally:
            record.state = "stopped"
            self.bus.unsubscribe_owner(name)
            await self.bus.emit(Event(EVENT_PLUGIN_STOPPED, {"name": name}, source="framework"))
            self.log.info("plugin %s stopped", name)
        return True

    async def enable(self, name: str) -> bool:
        record = self.records.get(name)
        if record is None:
            return False
        self._set_override(name, True)
        record.enabled = True
        if record.plugin is not None and record.state != "running":
            if record.state == "error":
                await self.reload_plugin(name)
                return self.records[name].state == "running"
            return await self.start_plugin(name)
        return record.state == "running"

    async def disable(self, name: str) -> bool:
        record = self.records.get(name)
        if record is None:
            return False
        self._set_override(name, False)
        record.enabled = False
        await self.stop_plugin(name)
        record.state = "disabled"
        return True

    async def reload_plugin(self, name: str) -> PluginRecord:
        if name in self.records:
            await self.stop_plugin(name)
            self.records.pop(name, None)
        await self.load_plugin(name)
        record = self.records[name]
        if record.plugin is not None and record.enabled:
            await self.start_plugin(name)
        return record

    async def reload_all(self) -> list[PluginRecord]:
        await self.stop_all()
        self.records.clear()
        await self.load_all()
        await self.start_all()
        return list(self.records.values())

    # ------------------------------------------------------------------ state
    def _get_override(self, name: str) -> Optional[bool]:
        try:
            return self.storage.get_module_override(_override_key(name))
        except Exception:
            return None

    def _set_override(self, name: str, enabled: bool) -> None:
        self.storage.set_module_override(_override_key(name), enabled)

    def clear_override(self, name: str) -> None:
        self.storage.clear_module_override(_override_key(name))

    def status(self) -> list[dict[str, Any]]:
        return [
            {
                "name": r.name,
                "state": r.state,
                "enabled": r.enabled,
                "description": getattr(r.plugin, "description", "") if r.plugin else "",
                "version": getattr(r.plugin, "version", "") if r.plugin else "",
                "error": r.last_error,
            }
            for r in sorted(self.records.values(), key=lambda r: r.name)
        ]

    def get(self, name: str) -> Optional[PluginRecord]:
        return self.records.get(name)

    # ------------------------------------------------------------------ errors
    def _on_plugin_error(self, owner: str, exc: BaseException) -> None:
        record = self.records.get(owner)
        if record is not None:
            record.last_error = f"{type(exc).__name__}: {exc}"
        self._schedule_error_emit(owner, exc)

    async def _emit_plugin_error(self, name: str, exc: BaseException) -> None:
        if self._emitting_error:
            self.log.error("plugin_error for %s suppressed (already emitting an error event)", name)
            return
        self._emitting_error = True
        try:
            await self.bus.emit(
                Event(EVENT_PLUGIN_ERROR, {"plugin": name, "error": f"{type(exc).__name__}: {exc}"}, source="framework")
            )
        except Exception:
            self.log.exception("failed to emit plugin_error for %s", name)
        finally:
            self._emitting_error = False

    @staticmethod
    async def _maybe_await(value: Any) -> Any:
        if inspect.isawaitable(value):
            return await value
        return value
