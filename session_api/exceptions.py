"""Exception hierarchy for session_api. All errors carry HTTP status and the
sidecar's machine-readable message when available."""
from __future__ import annotations

from typing import Optional


class SessionAPIError(Exception):
    """Base error for all session_api failures."""

    def __init__(self, message: str, *, status: Optional[int] = None, code: Optional[int] = None):
        super().__init__(message)
        self.status = status
        self.code = code


class SessionUnavailableError(SessionAPIError):
    """The sidecar could not be reached (not running, wrong port, connection refused)."""


class AuthenticationError(SessionAPIError):
    """401: missing or wrong bearer token."""


class BadRequestError(SessionAPIError):
    """400: the request was rejected as invalid."""


class NotFoundError(SessionAPIError):
    """404: unknown endpoint or resource."""


class SidecarError(SessionAPIError):
    """5xx or other server-side failure inside the sidecar or the Session client."""
