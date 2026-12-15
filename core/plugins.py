"""Plugin-Manager.

Plugins liegen in modules/<name>/plugin.py und definieren eine Klasse `Plugin`.
Plugins erhalten nur eingehende Fremdnachrichten (eigene Sync-Kopien werden
vorher in core/pipeline.py verworfen).

Vertrag:
    class Plugin:
        name = "<modulname>"          # optional, Default = Verzeichnisname
        def __init__(self, ctx: PluginContext): ...
        def handle(self, msg: dict) -> None: ...   # optional
        def on_start(self) -> None: ...            # optional
        def on_stop(self) -> None: ...             # optional

Aktivierung: config/bot.yml (modules.<name>: true/false), ueberschreibbar
zur Laufzeit via CLI (enable/disable) - Overrides liegen in SQLite
(module_overrides) und schlagen die YAML-Konfiguration.
"""
from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any, Callable, Optional

from core.config import load_yaml
from core.logger import setup_logging
from core.storage import Storage

logger = setup_logging()

MODULES_DIR = Path(__file__).resolve().parent.parent / "modules"


class PluginContext:
    """Abhaengigkeiten, die ein Plugin bekommt."""

    def __init__(
        self,
        storage: Storage,
        bot_config: Any,
        groups: dict[str, Any],
        send_fn: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.storage = storage
        self.bot_config = bot_config
        self.groups = groups
        self._send_fn = send_fn
        self.logger = setup_logging()

    def module_config(self, name: str) -> dict[str, Any]:
        raw = load_yaml(f"{name}.yml")
        return raw.get(name, raw) if isinstance(raw, dict) else {}

    @property
    def timezone(self) -> str:
        return getattr(self.bot_config, "timezone", "Europe/Berlin")

    def send(self, to: str, text: str) -> bool:
        if self._send_fn is None:
            self.logger.warning("send() ohne verbundenen Client aufgerufen (to=%s)", to)
            return False
        try:
            self._send_fn(to, text)
            return True
        except Exception:
            self.logger.exception("Senden an %s fehlgeschlagen", to)
            return False


class PluginManager:
    def __init__(self, ctx: PluginContext, bot_modules: dict[str, bool]) -> None:
        self.ctx = ctx
        self.bot_modules = dict(bot_modules or {})
        self.plugins: dict[str, Any] = {}

    # --- Aktivierung ---------------------------------------------------------
    def configured_enabled(self, name: str) -> bool:
        return bool(self.bot_modules.get(name, True))

    def is_enabled(self, name: str) -> bool:
        override = self.ctx.storage.get_module_override(name)
        return override if override is not None else self.configured_enabled(name)

    def set_enabled(self, name: str, enabled: bool) -> None:
        self.ctx.storage.set_module_override(name, enabled)

    def available_modules(self) -> list[str]:
        if not MODULES_DIR.is_dir():
            return []
        return sorted(
            p.name for p in MODULES_DIR.iterdir() if p.is_dir() and (p / "plugin.py").exists()
        )

    # --- Lifecycle -------------------------------------------------------------
    def load(self) -> None:
        for name in self.available_modules():
            if not self.is_enabled(name):
                logger.info("Modul %s deaktiviert - uebersprungen", name)
                continue
            try:
                module = importlib.import_module(f"modules.{name}.plugin")
                plugin_cls = getattr(module, "Plugin")
                plugin = plugin_cls(self.ctx)
                if hasattr(plugin, "on_start"):
                    plugin.on_start()
                self.plugins[name] = plugin
                logger.info("Modul %s geladen", name)
            except Exception:
                logger.exception("Modul %s konnte nicht geladen werden", name)

    def stop(self) -> None:
        for name, plugin in self.plugins.items():
            try:
                if hasattr(plugin, "on_stop"):
                    plugin.on_stop()
            except Exception:
                logger.exception("Fehler beim Stoppen von Modul %s", name)

    def dispatch(self, msg: dict[str, Any]) -> None:
        for name, plugin in self.plugins.items():
            handler = getattr(plugin, "handle", None)
            if handler is None:
                continue
            try:
                handler(msg)
            except Exception:
                logger.exception("Fehler in Modul %s bei Nachricht %s", name, msg.get("hash"))

    def tick(self) -> None:
        """Ruft tick() aller Plugins auf (z.B. Scheduler). Fehler werden geloggt."""
        for name, plugin in self.plugins.items():
            tick = getattr(plugin, "tick", None)
            if tick is None:
                continue
            try:
                tick()
            except Exception:
                logger.exception("Fehler in tick() von Modul %s", name)

    def status(self) -> list[dict[str, Any]]:
        result = []
        for name in self.available_modules():
            override = self.ctx.storage.get_module_override(name)
            result.append(
                {
                    "module": name,
                    "configured": self.configured_enabled(name),
                    "override": override,
                    "enabled": self.is_enabled(name),
                    "loaded": name in self.plugins,
                }
            )
        return result
