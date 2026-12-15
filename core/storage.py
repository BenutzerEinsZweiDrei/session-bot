"""SQLite-Persistenz.

Tabellen:
- messages: gesehene Nachrichten (Dedup ueber hash)
- users: bekannte Sender (fuer Welcome)
- module_overrides: Laufzeit-Schalter fuer Module (enable/disable via CLI)
- scheduled_messages: geplante/wiederkehrende Nachrichten
- meta: freie Key/Value-Werte (z.B. Scheduler-State)

Thread-sicher: Verbindungen werden mit check_same_thread=False geoeffnet und
Zugriffe ueber ein Lock serialisiert (Plugins laufen ggf. in Worker-Threads).
"""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional


class _LockedConnection:
    """Serialisiert execute/commit ueber ein einziges Lock."""

    def __init__(self, conn: sqlite3.Connection, lock: threading.RLock):
        self._conn = conn
        self._lock = lock

    def execute(self, *args: Any, **kwargs: Any):
        with self._lock:
            return self._conn.execute(*args, **kwargs)

    def executemany(self, *args: Any, **kwargs: Any):
        with self._lock:
            return self._conn.executemany(*args, **kwargs)

    def executescript(self, *args: Any, **kwargs: Any):
        with self._lock:
            return self._conn.executescript(*args, **kwargs)

    def commit(self) -> None:
        with self._lock:
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @property
    def raw(self) -> sqlite3.Connection:
        return self._conn

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = BASE_DIR / "data" / "bot.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    hash TEXT PRIMARY KEY,
    namespace INTEGER,
    sender TEXT,
    timestamp INTEGER,
    type TEXT,
    body TEXT,
    received_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    session_id TEXT PRIMARY KEY,
    first_seen INTEGER NOT NULL,
    welcomed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS module_overrides (
    module TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS scheduled_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target TEXT NOT NULL,
    body TEXT NOT NULL,
    run_at INTEGER,
    interval_seconds INTEGER,
    daily_time TEXT,
    timezone TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_run INTEGER,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


class Storage:
    def __init__(self, db_path: str | Path = DEFAULT_DB):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        raw = sqlite3.connect(str(self.db_path), check_same_thread=False)
        raw.row_factory = sqlite3.Row
        self._conn = _LockedConnection(raw, self._lock)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # --- messages / dedup -------------------------------------------------
    def is_duplicate(self, msg_hash: Optional[str]) -> bool:
        if not msg_hash:
            return False
        row = self._conn.execute("SELECT 1 FROM messages WHERE hash = ?", (msg_hash,)).fetchone()
        return row is not None

    def record_message(self, msg: dict[str, Any]) -> None:
        self._conn.execute(
            "INSERT OR IGNORE INTO messages(hash, namespace, sender, timestamp, type, body, received_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (
                msg.get("hash"),
                msg.get("namespace"),
                msg.get("from"),
                msg.get("timestamp"),
                msg.get("type"),
                msg.get("body"),
                int(time.time()),
            ),
        )
        self._conn.commit()

    # --- users / welcome ---------------------------------------------------
    def is_known_user(self, session_id: str) -> bool:
        return self._conn.execute(
            "SELECT 1 FROM users WHERE session_id = ?", (session_id,)
        ).fetchone() is not None

    def mark_user_seen(self, session_id: str, welcomed: bool = False) -> None:
        self._conn.execute(
            "INSERT INTO users(session_id, first_seen, welcomed) VALUES (?,?,?)"
            " ON CONFLICT(session_id) DO UPDATE SET welcomed = MAX(welcomed, excluded.welcomed)",
            (session_id, int(time.time()), 1 if welcomed else 0),
        )
        self._conn.commit()

    # --- module overrides ---------------------------------------------------
    def get_module_override(self, module: str) -> Optional[bool]:
        row = self._conn.execute(
            "SELECT enabled FROM module_overrides WHERE module = ?", (module,)
        ).fetchone()
        return None if row is None else bool(row["enabled"])

    def set_module_override(self, module: str, enabled: bool) -> None:
        self._conn.execute(
            "INSERT INTO module_overrides(module, enabled) VALUES (?,?)"
            " ON CONFLICT(module) DO UPDATE SET enabled = excluded.enabled",
            (module, 1 if enabled else 0),
        )
        self._conn.commit()

    def clear_module_override(self, module: str) -> None:
        self._conn.execute("DELETE FROM module_overrides WHERE module = ?", (module,))
        self._conn.commit()

    # --- scheduled messages ---------------------------------------------------
    def add_scheduled(
        self,
        target: str,
        body: str,
        run_at: Optional[int] = None,
        interval_seconds: Optional[int] = None,
        daily_time: Optional[str] = None,
        timezone: Optional[str] = None,
    ) -> int:
        cur = self._conn.execute(
            "INSERT INTO scheduled_messages(target, body, run_at, interval_seconds,"
            " daily_time, timezone, created_at) VALUES (?,?,?,?,?,?,?)",
            (target, body, run_at, interval_seconds, daily_time, timezone, int(time.time())),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def list_scheduled(self, only_enabled: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM scheduled_messages"
        if only_enabled:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY id"
        return [dict(r) for r in self._conn.execute(sql).fetchall()]

    def remove_scheduled(self, msg_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM scheduled_messages WHERE id = ?", (msg_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def due_scheduled(self, now_ts: int) -> list[dict[str, Any]]:
        """Einmalige Jobs (run_at <= now) und Intervall-Jobs, die faellig sind.

        daily_time-Jobs werden hier nicht aufgeloest (brauchen lokale Zeit);
        das uebernimmt core.scheduler.compute_due mit Zeitzonen-Support.
        """
        rows = self._conn.execute(
            "SELECT * FROM scheduled_messages WHERE enabled = 1 AND daily_time IS NULL"
            " AND ("
            "   (run_at IS NOT NULL AND interval_seconds IS NULL AND run_at <= ?)"
            "   OR (interval_seconds IS NOT NULL"
            "       AND (last_run IS NULL OR last_run + interval_seconds <= ?))"
            " )",
            (now_ts, now_ts),
        ).fetchall()
        return [dict(r) for r in rows]

    def list_daily_scheduled(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM scheduled_messages WHERE enabled = 1 AND daily_time IS NOT NULL"
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_scheduled_run(self, msg_id: int, now_ts: int, disable_if_once: bool = True) -> None:
        row = self._conn.execute(
            "SELECT interval_seconds FROM scheduled_messages WHERE id = ?", (msg_id,)
        ).fetchone()
        if row is None:
            return
        if row["interval_seconds"] is None and disable_if_once:
            self._conn.execute(
                "UPDATE scheduled_messages SET last_run = ?, enabled = 0 WHERE id = ?",
                (now_ts, msg_id),
            )
        else:
            self._conn.execute(
                "UPDATE scheduled_messages SET last_run = ? WHERE id = ?", (now_ts, msg_id)
            )
        self._conn.commit()

    # --- meta ------------------------------------------------------------------
    def get_meta(self, key: str) -> Optional[str]:
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO meta(key, value) VALUES (?,?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self._conn.commit()
