"""Integration test: Python client <-> session-sidecar (local, no Session network).

Spawns the sidecar with a throwaway account and an unreachable relay
(ws://127.0.0.1:9/wisp/) so no real network traffic happens. Requires node and
`npm install` having been run in session-sidecar/.
"""
from __future__ import annotations

import asyncio
import shutil
import socket
import subprocess
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SIDECAR = REPO / "session-sidecar"

from session_api import (  # noqa: E402
    BadRequestError,
    Session,
)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for_health(url: str, deadline: float) -> bool:
    import urllib.request

    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


@unittest.skipUnless(shutil.which("node"), "node not available")
@unittest.skipUnless((SIDECAR / "node_modules").is_dir(), "session-sidecar dependencies not installed")
class SessionSidecarTests(unittest.IsolatedAsyncioTestCase):
    proc: subprocess.Popen
    data_dir: Path
    port: int
    token: str

    @classmethod
    def setUpClass(cls) -> None:
        import tempfile

        cls.data_dir = Path(tempfile.mkdtemp(prefix="sidecar-test-"))
        cls.port = free_port()
        env = {
            "PATH": os_environ_path(),
            "SESSION_SIDECAR_DATA": str(cls.data_dir),
            "SESSION_SIDECAR_PORT": str(cls.port),
            "SESSION_SIDECAR_FAST_KDF": "1",
            "SESSION_SIDECAR_CREATE_ACCOUNT": "1",
            "SESSION_RELAYS": "ws://127.0.0.1:9/wisp/",
            "HOME": str(cls.data_dir),
        }
        cls.proc = subprocess.Popen(
            ["node", "--import", "tsx", "src/server.ts"],
            cwd=SIDECAR,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if not wait_for_health(f"http://127.0.0.1:{cls.port}/health", time.time() + 60):
            cls.proc.terminate()
            out = cls.proc.stdout.read() if cls.proc.stdout else ""
            raise RuntimeError(f"sidecar did not become healthy; output:\n{out}")
        cls.token = (cls.data_dir / "token").read_text(encoding="utf-8").strip()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        shutil.rmtree(cls.data_dir, ignore_errors=True)

    async def test_01_auth_required(self) -> None:
        import httpx

        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{self.port}") as anon:
            resp = await anon.get("/v1/status")
            self.assertEqual(resp.status_code, 401)

    def make_session(self) -> Session:
        return Session(base_url=f"http://127.0.0.1:{self.port}", token=self.token, timeout=10.0)

    async def test_02_connect_and_status(self) -> None:
        async with self.make_session() as session:
            status = await session.connect()
            self.assertTrue(status.connected)
            self.assertTrue(status.session_id and status.session_id.startswith("05"))
            self.assertEqual(len(status.session_id or ""), 66)
            again = await session.get_status()
            self.assertTrue(again.connected)

    async def test_03_groups_contacts_messages_empty(self) -> None:
        async with self.make_session() as session:
            self.assertEqual(await session.get_groups(), [])
            self.assertEqual(await session.get_contacts(), [])
            msgs = await session.get_messages("05" + "ab" * 32)
            self.assertEqual(msgs, [])

    async def test_04_send_validation(self) -> None:
        async with self.make_session() as session:
            with self.assertRaises(BadRequestError):
                await session.send_message("not-an-id", "hello")
            with self.assertRaises(BadRequestError):
                await session.send_message("05" + "ab" * 32, "   ")

    async def test_05_send_is_async_and_stores_locally(self) -> None:
        # Session-Web is offline-first: send_message returns the locally stored
        # message immediately; delivery (or failure) happens asynchronously and
        # surfaces via the message status and SSE events.
        async with self.make_session() as session:
            msg = await session.send_message("05" + "ab" * 32, "hello")
            self.assertEqual(msg.conversation_id, "05" + "ab" * 32)
            self.assertTrue(msg.outgoing)
            self.assertEqual(msg.body, "hello")
            self.assertIn(msg.status, ("sending", "sent", "failed"))

    async def test_06_subscribe_receives_connected_event(self) -> None:
        events = []
        seen = asyncio.Event()

        def cb(event):
            events.append(event)
            if event.type == "connected":
                seen.set()

        async with self.make_session() as session:
            sub = await session.subscribe(cb)
            try:
                await asyncio.wait_for(seen.wait(), timeout=10)
            finally:
                await sub.close()
        self.assertTrue(any(e.type == "connected" for e in events))


def os_environ_path() -> str:
    import os

    return os.environ.get("PATH", "/usr/bin:/bin")


if __name__ == "__main__":
    unittest.main()
