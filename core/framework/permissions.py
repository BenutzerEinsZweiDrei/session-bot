"""Permission roles for bot commands and plugin actions.

IMPORTANT: this is an internal convenience check for the bot, NOT a
cryptographically verified Session identity. Session IDs in the config are
trusted as entered by the operator; anyone who knows an ID is treated as its
owner. Do not use this for access control that protects secrets you would not
tell the config file to.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger("sessionbot.permissions")

ROLE_USER = "user"
ROLE_TRUSTED = "trusted"
ROLE_ADMIN = "admin"
ROLE_OWNER = "owner"
ROLE_BLOCKED = "blocked"

ROLE_RANK = {ROLE_BLOCKED: 0, ROLE_USER: 1, ROLE_TRUSTED: 2, ROLE_ADMIN: 3, ROLE_OWNER: 4}
KNOWN_ROLES = tuple(ROLE_RANK)

DEFAULT_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "permissions.yml"


class PermissionDenied(Exception):
    def __init__(self, session_id: str, required: str):
        super().__init__(f"session id {session_id!r} lacks permission (required: {required})")
        self.session_id = session_id
        self.required = required


def _looks_like_session_id(value: str) -> bool:
    return isinstance(value, str) and len(value) == 66 and value[:2] in ("05", "03", "00")


class PermissionManager:
    """Role lookup for session ids. Missing config -> everyone is `user`."""

    def __init__(self, roles: Optional[dict[str, list[str]]] = None, path: Optional[Path] = None):
        self.path = Path(path) if path else DEFAULT_PATH
        self._roles: dict[str, list[str]] = {r: [] for r in KNOWN_ROLES}
        if roles is not None:
            self._apply(roles, source="<memory>")
        else:
            self.reload()

    def reload(self) -> None:
        if not self.path.exists():
            self._roles = {r: [] for r in KNOWN_ROLES}
            logger.info("no permissions.yml at %s; everyone is 'user'", self.path)
            return
        try:
            raw = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            logger.error("permissions.yml is invalid YAML (%s); keeping empty role sets", exc)
            return
        if not isinstance(raw, dict):
            logger.error("permissions.yml must contain a mapping; keeping empty role sets")
            return
        self._roles = {r: [] for r in KNOWN_ROLES}
        self._apply(raw, source=str(self.path))

    def _apply(self, raw: dict, source: str) -> None:
        for key, value in raw.items():
            role = str(key).lower()
            if role not in ROLE_RANK:
                logger.warning("%s: unknown role %r (valid: %s)", source, key, ", ".join(KNOWN_ROLES))
                continue
            if value is None:
                continue
            if isinstance(value, str):
                value = [value]
            if not isinstance(value, list):
                logger.warning("%s: role %r must be a list of session ids", source, role)
                continue
            for entry in value:
                # YAML parses all-digit ids as numbers (and leading-0 numbers as octal);
                # session ids must therefore be quoted. Anything that is not a
                # well-formed string id is skipped loudly instead of mis-matched.
                sid = entry.strip() if isinstance(entry, str) else None
                if not sid:
                    logger.warning("%s: ignoring non-string or empty entry %r for role %r (quote session ids in YAML)", source, entry, role)
                    continue
                if not _looks_like_session_id(sid):
                    logger.warning("%s: %q does not look like a session id, still applying", source, sid)
                self._roles[role].append(sid)

    def role(self, session_id: str) -> str:
        if not session_id:
            return ROLE_BLOCKED
        sid = session_id.strip()
        for role in (ROLE_BLOCKED, ROLE_OWNER, ROLE_ADMIN, ROLE_TRUSTED):
            if sid in self._roles[role]:
                return role
        return ROLE_USER

    def rank(self, session_id: str) -> int:
        return ROLE_RANK[self.role(session_id)]

    def has(self, session_id: str, minimum: str) -> bool:
        minimum = minimum.lower()
        if minimum not in ROLE_RANK:
            raise ValueError(f"unknown role {minimum!r}")
        if self.role(session_id) == ROLE_BLOCKED:
            return False
        return self.rank(session_id) >= ROLE_RANK[minimum]

    def require(self, session_id: str, minimum: str) -> None:
        if not self.has(session_id, minimum):
            raise PermissionDenied(session_id, minimum)

    def is_blocked(self, session_id: str) -> bool:
        return self.role(session_id) == ROLE_BLOCKED
