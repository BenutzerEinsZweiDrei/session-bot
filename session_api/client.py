"""Async client for the local session-sidecar.

The sidecar (session-sidecar/, Node.js + the session-web client) owns the
Session connection; this client talks to it over 127.0.0.1 with a bearer
token. Token resolution order: explicit argument, SESSION_SIDECAR_TOKEN env
var, SESSION_SIDECAR_TOKEN_FILE, or the default <repo>/session-sidecar/data/token
file written by the sidecar on first start.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

import httpx

from session_api.exceptions import (
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    SessionAPIError,
    SessionUnavailableError,
    SidecarError,
)
from session_api.models import Contact, Event, Group, Message, Status

DEFAULT_PORT = 8797
_SSE_BACKOFF = (1.0, 2.0, 5.0, 10.0, 30.0)

EventCallback = Callable[[Event], Any]


def _repo_sidecar_data_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "session-sidecar" / "data"


def default_base_url() -> str:
    url = os.environ.get("SESSION_SIDECAR_URL")
    if url:
        return url.rstrip("/")
    port = os.environ.get("SESSION_SIDECAR_PORT", str(DEFAULT_PORT))
    return f"http://127.0.0.1:{port}"


def default_token() -> Optional[str]:
    token = os.environ.get("SESSION_SIDECAR_TOKEN")
    if token:
        return token.strip()
    env_file = os.environ.get("SESSION_SIDECAR_TOKEN_FILE")
    candidates = [Path(env_file)] if env_file else [_repo_sidecar_data_dir() / "token"]
    for path in candidates:
        try:
            value = path.read_text(encoding="utf-8").strip()
            if value:
                return value
        except OSError:
            continue
    return None


class Subscription:
    """Handle for a running subscribe() subscription."""

    def __init__(self, task: asyncio.Task):
        self._task = task

    async def close(self) -> None:
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass

    @property
    def closed(self) -> bool:
        return self._task.done()


class Session:
    """Async client for the session-sidecar. Use as an async context manager."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        token: Optional[str] = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = (base_url or default_base_url()).rstrip("/")
        self.token = token if token is not None else default_token()
        self._timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self) -> "Session":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @property
    def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            headers = {"authorization": f"Bearer {self.token}"} if self.token else {}
            self._client = httpx.AsyncClient(base_url=self.base_url, headers=headers, timeout=self._timeout)
        return self._client

    def _require_token(self) -> None:
        if not self.token:
            raise AuthenticationError(
                "no sidecar token; set SESSION_SIDECAR_TOKEN or run the sidecar once so it writes "
                f"{_repo_sidecar_data_dir() / 'token'}"
            )

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        self._require_token()
        try:
            response = await self._http.request(method, path, **kwargs)
        except httpx.ConnectError as exc:
            raise SessionUnavailableError(
                f"cannot reach the session-sidecar at {self.base_url} (is it running? see session-sidecar/README.md)"
            ) from exc
        except httpx.TimeoutException as exc:
            raise SessionUnavailableError(f"session-sidecar at {self.base_url} timed out: {exc}") from exc
        if response.status_code >= 400:
            self._raise_for_status(response)
        try:
            return response.json()
        except json.JSONDecodeError as exc:
            raise SidecarError(f"invalid JSON from sidecar: {exc}", status=response.status_code) from exc

    def _raise_for_status(self, response: httpx.Response) -> None:
        try:
            body = response.json()
            message = str(body.get("error", {}).get("message") or body)
        except Exception:
            message = response.text[:300] or f"HTTP {response.status_code}"
        status = response.status_code
        if status == 401:
            raise AuthenticationError(message, status=status, code=status)
        if status == 400:
            raise BadRequestError(message, status=status, code=status)
        if status == 404:
            raise NotFoundError(message, status=status, code=status)
        raise SidecarError(message, status=status, code=status)

    # --- API -----------------------------------------------------------------

    async def connect(self) -> Status:
        data = await self._request("POST", "/v1/connect")
        return Status.from_dict(data)

    async def disconnect(self) -> Status:
        data = await self._request("POST", "/v1/disconnect")
        return Status.from_dict(data)

    async def get_status(self) -> Status:
        data = await self._request("GET", "/v1/status")
        return Status.from_dict(data)

    async def get_groups(self) -> list[Group]:
        data = await self._request("GET", "/v1/groups")
        return [Group.from_dict(g) for g in data.get("groups", [])]

    async def get_messages(self, conversation_id: str, limit: int = 100) -> list[Message]:
        if not conversation_id:
            raise BadRequestError("conversation_id must not be empty")
        data = await self._request(
            "GET", "/v1/messages", params={"conversation_id": conversation_id, "limit": int(limit)}
        )
        return [Message.from_dict(m) for m in data.get("messages", [])]

    async def send_message(self, conversation_id: str, text: str) -> Message:
        if not text or not text.strip():
            raise BadRequestError("text must not be empty")
        data = await self._request(
            "POST", "/v1/messages", json={"conversation_id": conversation_id, "body": text}
        )
        return Message.from_dict(data["message"])

    async def get_contacts(self) -> list[Contact]:
        data = await self._request("GET", "/v1/contacts")
        return [Contact.from_dict(c) for c in data.get("contacts", [])]

    async def subscribe(self, callback: EventCallback, *, reconnect: bool = True) -> Subscription:
        """Subscribe to sidecar events (SSE).

        The callback may be a plain or async function and receives an Event.
        Events of type 'connected'/'disconnected' are emitted around reconnects.
        The subscription reconnects automatically with exponential backoff
        unless reconnect=False.
        """
        self._require_token()

        async def _emit(event: Event) -> None:
            result = callback(event)
            if inspect.isawaitable(result):
                await result

        async def run() -> None:
            attempt = 0
            while True:
                try:
                    await self._stream_events(_emit)
                    attempt = 0
                except asyncio.CancelledError:
                    raise
                except SessionAPIError:
                    raise
                except Exception as exc:
                    await _emit(Event("disconnected", {"reason": str(exc)[:200]}))
                if not reconnect:
                    return
                delay = _SSE_BACKOFF[min(attempt, len(_SSE_BACKOFF) - 1)]
                attempt += 1
                await asyncio.sleep(delay)

        task = asyncio.create_task(run(), name="session-sidecar-events")
        return Subscription(task)

    async def _stream_events(self, emit: Callable[[Event], Awaitable[None]]) -> None:
        headers = {"accept": "text/event-stream"}
        async with self._http.stream("GET", "/v1/events", headers=headers, timeout=httpx.Timeout(None, connect=10.0)) as response:
            if response.status_code == 401:
                raise AuthenticationError("unauthorized: invalid sidecar token", status=401, code=401)
            if response.status_code >= 400:
                raise SidecarError(f"event stream failed with HTTP {response.status_code}", status=response.status_code)
            await emit(Event("connected", {}))
            data_lines: list[str] = []
            async for line in response.aiter_lines():
                if line == "":
                    if data_lines:
                        payload = "\n".join(data_lines)
                        data_lines = []
                        try:
                            parsed = json.loads(payload)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(parsed, dict) and parsed.get("type"):
                            await emit(Event(str(parsed["type"]), parsed))
                    continue
                if line.startswith(":"):  # heartbeat / comment
                    continue
                if line.startswith("data:"):
                    data_lines.append(line[len("data:"):].lstrip())
