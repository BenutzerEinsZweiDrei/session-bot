"""Async Python client for the local session-sidecar (Node.js HTTP bridge).

The sidecar wraps the Session Web (portbuster/session-web) client and keeps
the Session network connection alive in the background. This package talks
to it over 127.0.0.1 only.
"""
from session_api.models import Contact, Event, Group, GroupMember, Message, Status
from session_api.exceptions import (
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    SessionAPIError,
    SessionUnavailableError,
    SidecarError,
)
from session_api.client import Session

__all__ = [
    "Session",
    "Status",
    "Message",
    "Group",
    "GroupMember",
    "Contact",
    "Event",
    "SessionAPIError",
    "SessionUnavailableError",
    "AuthenticationError",
    "BadRequestError",
    "NotFoundError",
    "SidecarError",
]

__version__ = "0.1.0"
