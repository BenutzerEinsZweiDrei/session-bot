"""Typed models for the session-sidecar API. All models are plain dataclasses."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class Message:
    id: str
    conversation_id: str
    author: str
    outgoing: bool
    sent_at: Optional[int]
    received_at: Optional[int]
    kind: str
    body: Optional[str]
    status: Optional[str]
    expires_at: Optional[int]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Message":
        return cls(
            id=str(data.get("id", "")),
            conversation_id=str(data.get("conversation_id", "")),
            author=str(data.get("author", "")),
            outgoing=bool(data.get("outgoing", False)),
            sent_at=_opt_int(data.get("sent_at")),
            received_at=_opt_int(data.get("received_at")),
            kind=str(data.get("kind", "unknown")),
            body=data.get("body"),
            status=data.get("status"),
            expires_at=_opt_int(data.get("expires_at")),
        )

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class GroupMember:
    session_id: str
    name: Optional[str]
    admin: bool

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "GroupMember":
        return cls(
            session_id=str(data.get("session_id", "")),
            name=data.get("name"),
            admin=bool(data.get("admin", False)),
        )


@dataclass(frozen=True)
class Group:
    id: str
    name: Optional[str]
    description: Optional[str]
    admin: bool
    member_count: int
    members: tuple[GroupMember, ...] = field(default_factory=tuple)
    invite_pending: bool = False
    kicked: bool = False
    destroyed: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Group":
        return cls(
            id=str(data.get("id", "")),
            name=data.get("name"),
            description=data.get("description"),
            admin=bool(data.get("admin", False)),
            member_count=int(data.get("member_count", 0)),
            members=tuple(GroupMember.from_dict(m) for m in data.get("members", [])),
            invite_pending=bool(data.get("invite_pending", False)),
            kicked=bool(data.get("kicked", False)),
            destroyed=bool(data.get("destroyed", False)),
        )

    @property
    def is_group(self) -> bool:
        return self.id.startswith("03")


@dataclass(frozen=True)
class Contact:
    id: str
    name: str
    unread: int
    last_activity: Optional[int]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Contact":
        return cls(
            id=str(data.get("id", "")),
            name=str(data.get("name", "")),
            unread=int(data.get("unread", 0)),
            last_activity=_opt_int(data.get("last_activity")),
        )


@dataclass(frozen=True)
class Status:
    connected: bool
    net_status: str
    session_id: Optional[str]
    account_created: bool
    groups: int
    sse_subscribers: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Status":
        return cls(
            connected=bool(data.get("connected", False)),
            net_status=str(data.get("net_status", "unknown")),
            session_id=data.get("session_id"),
            account_created=bool(data.get("account_created", False)),
            groups=int(data.get("groups", 0)),
            sse_subscribers=int(data.get("sse_subscribers", 0)),
        )


@dataclass(frozen=True)
class Event:
    """An event from the sidecar's SSE stream.

    `type` is one of 'connected' and 'disconnected' (client-side lifecycle),
    'status', 'conversation' or 'message'. For 'message' events, `message`
    holds a parsed :class:`Message`; for 'conversation' events, `conversation_id`
    and `unread` are set. `raw` keeps the full payload.
    """

    type: str
    raw: dict[str, Any]

    @property
    def message(self) -> Optional[Message]:
        if self.type == "message" and isinstance(self.raw.get("message"), dict):
            return Message.from_dict(self.raw["message"])
        return None

    @property
    def conversation_id(self) -> Optional[str]:
        if self.type == "message":
            return self.raw.get("conversation_id")
        return self.raw.get("id") or self.raw.get("conversation_id")

    @property
    def unread(self) -> Optional[int]:
        value = self.raw.get("unread")
        return int(value) if value is not None else None

    @property
    def net_status(self) -> Optional[str]:
        value = self.raw.get("net_status")
        return str(value) if value is not None else None


def _opt_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
