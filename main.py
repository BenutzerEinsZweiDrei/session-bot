"""Einstiegspunkt: CLI und Bot-Start.

Befehle: status, send, poll, run, run-web, groups, modules, enable, disable,
logs, test, schedule (add/list/remove), plugins, plugin (list|info|enable|disable|reload).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import signal
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from core.client import SessionBotClient
from core.config import load_bot_config, load_secrets, load_yaml
from core.events import EventBus, normalize_message
from core.logger import setup_logging
from core.pipeline import process_incoming
from core.plugins import PluginContext, PluginManager
from core.storage import Storage

logger = setup_logging()
BASE_DIR = Path(__file__).resolve().parent


def get_client() -> SessionBotClient:
    cfg = load_bot_config()
    secrets = load_secrets()
    mnemonic = secrets.get("mnemonic")
    if mnemonic:
        return SessionBotClient(cfg, mnemonic=mnemonic)
    return SessionBotClient(cfg)


def get_storage() -> Storage:
    return Storage()


def load_groups() -> dict:
    raw = load_yaml("groups.yml")
    groups = raw.get("groups", {}) if isinstance(raw, dict) else {}
    return groups or {}


def build_context(storage: Storage, client: SessionBotClient | None = None) -> PluginContext:
    cfg = load_bot_config()
    groups = load_groups()
    send_fn = (lambda to, text: client.send_message(to, text)) if client else None
    return PluginContext(storage=storage, bot_config=cfg, groups=groups, send_fn=send_fn)


def cmd_status(_: argparse.Namespace) -> int:
    cfg = load_bot_config()
    print(f"Bot:       {cfg.name}")
    print(f"Timezone:  {cfg.timezone}")
    print(f"Poll:      {cfg.poll_interval_seconds}s")
    print(f"Modules:   {cfg.modules}")
    has_mnemonic = bool(load_secrets().get("mnemonic") or os.environ.get("SESSION_MNEMONIC"))
    print(f"Mnemonic:  {'gesetzt' if has_mnemonic else 'FEHLT (SESSION_MNEMONIC)'}")
    print(f"Groups:    {len(load_groups())} konfiguriert (config/groups.yml)")
    return 0


def cmd_groups(_: argparse.Namespace) -> int:
    groups = load_groups()
    if not groups:
        print("Keine Gruppen konfiguriert (config/groups.yml).")
        print("Hinweis: session-python kann keine Gruppen abfragen; IDs manuell eintragen.")
        return 0
    for gid, meta in groups.items():
        name = (meta or {}).get("name", "?") if isinstance(meta, dict) else "?"
        print(f"{gid}  {name}")
    return 0


def cmd_send(args: argparse.Namespace) -> int:
    client = get_client()
    result = client.send_message(to=args.to, text=args.text)
    print(f"Gesendet. Hash: {result.get('messageHash')} Timestamp: {result.get('timestamp')}")
    client.close()
    return 0


def cmd_poll(_: argparse.Namespace) -> int:
    client = get_client()
    messages = client.poll_once()
    if not messages:
        print("Keine neuen Nachrichten.")
    for msg in messages:
        norm = normalize_message(msg)
        print(f"[{norm['timestamp']}] {norm['from']}: type={norm['type']} body={norm['body']!r}")
    client.close()
    return 0


def cmd_run(_: argparse.Namespace) -> int:
    cfg = load_bot_config()
    storage = get_storage()
    client = get_client()
    ctx = build_context(storage, client)
    bus = EventBus()
    manager = PluginManager(ctx, cfg.modules)
    manager.load()

    def handle(raw: dict) -> None:
        process_incoming(raw, client.session_id, storage, bus, manager)

    signal.signal(signal.SIGTERM, lambda *_: client.stop())
    signal.signal(signal.SIGINT, lambda *_: client.stop())

    try:
        client.run_forever(handle, on_cycle=manager.tick)
    except KeyboardInterrupt:
        client.stop()
    finally:
        manager.stop()
        storage.close()
    return 0


def cmd_modules(_: argparse.Namespace) -> int:
    storage = get_storage()
    cfg = load_bot_config()
    ctx = build_context(storage)
    manager = PluginManager(ctx, cfg.modules)
    for row in manager.status():
        state = "an" if row["enabled"] else "aus"
        src = "override" if row["override"] is not None else "config"
        print(f"{row['module']:12} {state:3} ({src})")
    storage.close()
    return 0


def _set_module(name: str, enabled: bool) -> int:
    storage = get_storage()
    cfg = load_bot_config()
    ctx = build_context(storage)
    manager = PluginManager(ctx, cfg.modules)
    if name not in manager.available_modules():
        print(f"Unbekanntes Modul: {name}. Verfuegbar: {', '.join(manager.available_modules())}")
        storage.close()
        return 1
    manager.set_enabled(name, enabled)
    print(f"Modul {name}: {'aktiviert' if enabled else 'deaktiviert'} (Override gespeichert, wirkt ab naechstem Start)")
    storage.close()
    return 0


def cmd_enable(args: argparse.Namespace) -> int:
    return _set_module(args.module, True)


def cmd_disable(args: argparse.Namespace) -> int:
    return _set_module(args.module, False)


def cmd_logs(args: argparse.Namespace) -> int:
    log_path = BASE_DIR / "data" / "bot.log"
    if not log_path.exists():
        print("Keine Logdatei (data/bot.log) vorhanden.")
        return 0
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in lines[-args.lines:]:
        print(line)
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    ok = True
    print("== Konfiguration ==")
    try:
        cfg = load_bot_config()
        print(f"OK  bot.yml (name={cfg.name}, tz={cfg.timezone})")
    except Exception as exc:
        print(f"FEHLER bot.yml: {exc}")
        ok = False

    print("== Datenbank ==")
    try:
        storage = get_storage()
        storage.close()
        print("OK  data/bot.db initialisiert")
    except Exception as exc:
        print(f"FEHLER Datenbank: {exc}")
        ok = False

    print("== session-python ==")
    try:
        import session_python  # noqa: F401

        print("OK  session_python importierbar")
    except Exception as exc:
        print(f"FEHLER session-python: {exc}")
        ok = False

    print("== Mnemonic ==")
    has_mnemonic = bool(load_secrets().get("mnemonic") or os.environ.get("SESSION_MNEMONIC"))
    print("OK  gesetzt" if has_mnemonic else "FEHLT (SESSION_MNEMONIC oder config/secrets.yml)")
    ok = ok and has_mnemonic

    if args.connect:
        print("== Verbindung ==")
        try:
            client = get_client()
            client.connect()
            print(f"OK  verbunden als {client.session_id}")
            client.close()
        except Exception as exc:
            print(f"FEHLER Verbindung: {exc}")
            ok = False

    return 0 if ok else 1


def cmd_schedule_add(args: argparse.Namespace) -> int:
    storage = get_storage()
    cfg = load_bot_config()
    if args.at:
        try:
            tz = ZoneInfo(args.timezone or cfg.timezone)
            run_at = int(datetime.strptime(args.at, "%Y-%m-%d %H:%M").replace(tzinfo=tz).timestamp())
        except ValueError:
            print("Ungueltiges Format fuer --at, erwartet 'YYYY-MM-DD HH:MM'")
            return 1
        job_id = storage.add_scheduled(args.target, args.text, run_at=run_at, timezone=args.timezone or cfg.timezone)
    elif args.daily:
        try:
            datetime.strptime(args.daily, "%H:%M")
        except ValueError:
            print("Ungueltiges Format fuer --daily, erwartet 'HH:MM'")
            return 1
        job_id = storage.add_scheduled(args.target, args.text, daily_time=args.daily, timezone=args.timezone or cfg.timezone)
    elif args.every:
        job_id = storage.add_scheduled(args.target, args.text, interval_seconds=int(args.every))
    else:
        print("Angabe erforderlich: --at 'YYYY-MM-DD HH:MM' | --daily 'HH:MM' | --every SEKUNDEN")
        return 1
    storage.close()
    print(f"Job {job_id} angelegt.")
    return 0


def cmd_schedule_list(_: argparse.Namespace) -> int:
    storage = get_storage()
    jobs = storage.list_scheduled()
    if not jobs:
        print("Keine geplanten Nachrichten.")
        storage.close()
        return 0
    for job in jobs:
        if job["daily_time"]:
            when = f"taeglich {job['daily_time']} ({job.get('timezone') or 'bot-tz'})"
        elif job["interval_seconds"]:
            when = f"alle {job['interval_seconds']}s"
        else:
            when = datetime.fromtimestamp(int(job["run_at"])).strftime("%Y-%m-%d %H:%M") if job["run_at"] else "?"
        status = "an" if job["enabled"] else "aus"
        print(f"#{job['id']} [{status}] {when} -> {job['target']}: {job['body']!r}")
    storage.close()
    return 0


def _plugin_manager():
    from core.framework import PluginManager

    storage = get_storage()
    manager = PluginManager(storage)
    return manager, storage


def _print_plugin_table(records) -> None:
    print(f"{'Plugin':<16} {'Status':<10} {'Enabled':<8} Beschreibung")
    for r in records:
        desc = r["description"] if len(r["description"]) <= 60 else r["description"][:57] + "..."
        enabled = "yes" if r["enabled"] else "no"
        print(f"{r['name']:<16} {r['state']:<10} {enabled:<8} {desc}")
        if r["error"]:
            print(f"    error: {r['error']}")


def cmd_plugins(_: argparse.Namespace) -> int:
    async def _list() -> None:
        manager, storage = _plugin_manager()
        try:
            await manager.load_all()
            _print_plugin_table(manager.status())
        finally:
            storage.close()

    asyncio.run(_list())
    return 0


def cmd_plugin_info(args: argparse.Namespace) -> int:
    async def _info() -> int:
        manager, storage = _plugin_manager()
        try:
            await manager.load_all()
            record = manager.get(args.name)
            if record is None:
                print(f"Unbekanntes Plugin: {args.name}")
                print(f"Verfuegbar: {', '.join(manager.discover())}")
                return 1
            plugin = record.plugin
            print(f"Name:        {record.name}")
            print(f"Beschreibung:{' ' + plugin.description if plugin else ''}")
            print(f"Version:     {getattr(plugin, 'version', '?') if plugin else '?'}")
            print(f"State:       {record.state}")
            print(f"Enabled:     {record.enabled}")
            print(f"Konfiguration: {record.config or {}}")
            if record.last_error:
                print(f"Last error:  {record.last_error}")
            return 0
        finally:
            storage.close()

    return asyncio.run(_info())


def cmd_plugin_enable(args: argparse.Namespace) -> int:
    return _plugin_toggle(args.name, True)


def cmd_plugin_disable(args: argparse.Namespace) -> int:
    return _plugin_toggle(args.name, False)


def _plugin_toggle(name: str, enable: bool) -> int:
    async def _toggle() -> int:
        manager, storage = _plugin_manager()
        try:
            await manager.load_all()
            record = manager.get(name)
            if record is None:
                print(f"Unbekanntes Plugin: {name}")
                print(f"Verfuegbar: {', '.join(manager.discover())}")
                return 1
            if enable:
                ok = await manager.enable(name)
                await manager.stop_all()
            else:
                ok = await manager.disable(name)
            print(f"Plugin {name}: {'aktiviert' if enable else 'deaktiviert'} (Override gespeichert)")
            print("Hinweis: Aenderung wirkt im laufenden Bot nach SIGHUP bzw. beim naechsten Start.")
            return 0 if ok else 1
        finally:
            storage.close()

    return asyncio.run(_toggle())


def cmd_plugin_reload(args: argparse.Namespace) -> int:
    async def _reload() -> int:
        manager, storage = _plugin_manager()
        try:
            if args.name:
                await manager.load_all()
                record = await manager.reload_plugin(args.name)
                print(f"Plugin {args.name}: state={record.state}" + (f" error={record.last_error}" if record.last_error else ""))
            else:
                records = await manager.reload_all()
                _print_plugin_table([
                    {"name": r.name, "state": r.state, "enabled": r.enabled,
                     "description": getattr(r.plugin, "description", "") if r.plugin else "",
                     "error": r.last_error}
                    for r in records
                ])
            print("Hinweis: 'plugin reload' validiert und laedt neu im CLI-Prozess.")
            print("Ein laufender Bot uebernimmt Plugin-Aenderungen per SIGHUP.")
            return 0
        finally:
            storage.close()

    return asyncio.run(_reload())


def cmd_run_web(_: argparse.Namespace) -> int:
    from core.framework.runner import run_web_bot

    return asyncio.run(run_web_bot())


def cmd_schedule_remove(args: argparse.Namespace) -> int:
    storage = get_storage()
    ok = storage.remove_scheduled(args.id)
    storage.close()
    print("Entfernt." if ok else f"Kein Job mit ID {args.id}.")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="sessionbot", description="Session Messenger Bot")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Konfiguration und Verbindung pruefen").set_defaults(func=cmd_status)

    p_send = sub.add_parser("send", help="Nachricht senden")
    p_send.add_argument("to", help="Empfaenger-Session-ID (66 Zeichen, Prefix 05)")
    p_send.add_argument("text", help="Nachrichtentext")
    p_send.set_defaults(func=cmd_send)

    sub.add_parser("poll", help="Einmalig Nachrichten abrufen").set_defaults(func=cmd_poll)
    sub.add_parser("run", help="Dauerbetrieb (Polling-Schleife, session-python)").set_defaults(func=cmd_run)
    sub.add_parser("run-web", help="Dauerbetrieb ueber den Session-Web-Sidecar (Plugins, async)").set_defaults(func=cmd_run_web)
    sub.add_parser("groups", help="Konfigurierte Gruppen anzeigen").set_defaults(func=cmd_groups)
    sub.add_parser("modules", help="Modul-Status anzeigen").set_defaults(func=cmd_modules)

    p_en = sub.add_parser("enable", help="Modul aktivieren")
    p_en.add_argument("module")
    p_en.set_defaults(func=cmd_enable)
    p_dis = sub.add_parser("disable", help="Modul deaktivieren")
    p_dis.add_argument("module")
    p_dis.set_defaults(func=cmd_disable)

    p_logs = sub.add_parser("logs", help="Letzte Log-Zeilen anzeigen")
    p_logs.add_argument("-n", "--lines", type=int, default=50)
    p_logs.set_defaults(func=cmd_logs)

    p_test = sub.add_parser("test", help="Selbsttest (Config, DB, Library)")
    p_test.add_argument("--connect", action="store_true", help="zusaetzlich Verbindung testen")
    p_test.set_defaults(func=cmd_test)

    p_sched = sub.add_parser("schedule", help="Geplante Nachrichten verwalten")
    sched_sub = p_sched.add_subparsers(dest="schedule_command", required=True)

    p_add = sched_sub.add_parser("add", help="Geplante Nachricht hinzufuegen")
    p_add.add_argument("target", help="Ziel-Session-ID")
    p_add.add_argument("text", help="Nachrichtentext")
    p_add.add_argument("--at", help="Einmalig, Format 'YYYY-MM-DD HH:MM'")
    p_add.add_argument("--daily", help="Taeglich, Format 'HH:MM'")
    p_add.add_argument("--every", type=int, help="Intervall in Sekunden")
    p_add.add_argument("--timezone", help="Zeitzone (Default: aus bot.yml)")
    p_add.set_defaults(func=cmd_schedule_add)

    sched_sub.add_parser("list", help="Geplante Nachrichten auflisten").set_defaults(func=cmd_schedule_list)

    p_rm = sched_sub.add_parser("remove", help="Geplante Nachricht entfernen")
    p_rm.add_argument("id", type=int)
    p_rm.set_defaults(func=cmd_schedule_remove)

    sub.add_parser("plugins", help="Plugins auflisten (Kurzform von 'plugin list')").set_defaults(func=cmd_plugins)
    p_plugin = sub.add_parser("plugin", help="Plugin-Verwaltung")
    plugin_sub = p_plugin.add_subparsers(dest="plugin_command", required=True)
    plugin_sub.add_parser("list", help="Plugins auflisten").set_defaults(func=cmd_plugins)
    p_info = plugin_sub.add_parser("info", help="Details zu einem Plugin")
    p_info.add_argument("name")
    p_info.set_defaults(func=cmd_plugin_info)
    p_en = plugin_sub.add_parser("enable", help="Plugin aktivieren")
    p_en.add_argument("name")
    p_en.set_defaults(func=cmd_plugin_enable)
    p_dis = plugin_sub.add_parser("disable", help="Plugin deaktivieren")
    p_dis.add_argument("name")
    p_dis.set_defaults(func=cmd_plugin_disable)
    p_reload = plugin_sub.add_parser("reload", help="Plugin(s) neu laden und validieren")
    p_reload.add_argument("name", nargs="?", default=None)
    p_reload.set_defaults(func=cmd_plugin_reload)

    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        logger.error("Fehler: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
