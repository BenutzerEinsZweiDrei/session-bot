"""Funktionstests fuer session-python ohne Zugangsdaten und ohne Netzwerk.

Die Ver- und Entschluesselung laeuft mit der echten Bibliothek (Protokoll,
Signaturen, Padding, Protobuf). Nur die Storage-Nodes, der Attachment-Server
und SOGS sind durch In-Memory-Fakes ersetzt. Die Tests beweisen daher, dass
Senden und Empfangen zueinander passen; sie beweisen NICHT, dass das echte
Session-Netz diese Nachrichten akzeptiert.
"""
from __future__ import annotations

import binascii
import hashlib
import inspect
import json
import unittest
from collections import defaultdict
from typing import Any

try:
    import nacl.signing
    from session_python import Poller, Session
    from session_python.crypto import (
        add_message_padding,
        decrypt_attachment,
        decrypt_profile,
        encrypt_attachment,
        encrypt_profile,
        encrypt_using_session_protocol,
        wrap_envelope,
    )
    from session_python.network import SessionNetwork
    from session_python.protobuf.signalservice_pb2 import Content, Envelope

    SESSION_PYTHON_OK = True
    IMPORT_ERROR = ""
except ImportError as exc:  # pragma: no cover
    SESSION_PYTHON_OK = False
    IMPORT_ERROR = str(exc)

SWARM = {"ip": "127.0.0.1", "port": "1"}


class FakeStorageNodes:
    """Minimaler In-Memory-Ersatz fuer Storage-Node-RPC und Attachment-Server."""

    def __init__(self) -> None:
        self.mailboxes: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.seen: dict[tuple[str, int], set[str]] = defaultdict(set)
        self.deletes: list[dict[str, Any]] = []
        self.files: dict[int, bytes] = {}
        self.counter = 0
        self.retrieve_params: list[dict[str, Any]] = []

    def batch(self, snode, requests_list, timeout=10, method="batch"):
        results = []
        for req in requests_list:
            name, params = req["method"], req["params"]
            if name == "store":
                self.counter += 1
                h = f"hash-{self.counter}"
                self.mailboxes[params["pubkey"]].append(
                    {"hash": h, "data": params["data"], "ns": params["namespace"]}
                )
                results.append({"code": 200, "body": {"hash": h}})
            elif name == "retrieve":
                self.retrieve_params.append(params)
                key = (params["pubkey"], params["namespace"])
                msgs = []
                for item in self.mailboxes[params["pubkey"]]:
                    if item["ns"] == params["namespace"] and item["hash"] not in self.seen[key]:
                        self.seen[key].add(item["hash"])
                        msgs.append({"hash": item["hash"], "data": item["data"]})
                results.append({"code": 200, "body": json.dumps({"messages": msgs})})
            elif name == "delete":
                self.deletes.append(params)
                results.append({"code": 200, "body": {"deleted": params["messages"]}})
            else:
                results.append({"code": 404, "body": {}})
        return results

    def upload(self, data: bytes, timeout: int = 30) -> dict:
        file_id = len(self.files) + 1
        self.files[file_id] = data
        return {"id": file_id, "url": f"http://filev2.getsession.org/file/{file_id}"}

    def download(self, file_id, timeout: int = 30) -> bytes:
        return self.files[int(file_id)]


def make_account(net: FakeStorageNodes, name: str) -> Session:
    from session_python.mnemonic import encode as encode_mnemonic

    seed_hex = binascii.hexlify(hashlib.sha256(name.encode()).digest()[:16]).decode()
    s = Session()
    s.set_mnemonic(encode_mnemonic(seed_hex), display_name=name)
    s.network.snode_batch_request = net.batch
    s.network.upload_attachment = net.upload
    s.network.download_attachment = net.download
    s.swarms_cache[s.get_session_id()] = [SWARM]
    s.our_swarm = SWARM
    return s


@unittest.skipUnless(SESSION_PYTHON_OK, f"session-python nicht importierbar: {IMPORT_ERROR}")
class SessionPythonFunctionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.net = FakeStorageNodes()
        self.alice = make_account(self.net, "alice")
        self.bob = make_account(self.net, "bob")
        self.alice_id = self.alice.get_session_id()
        self.bob_id = self.bob.get_session_id()
        self.bob.swarms_cache[self.alice_id] = [SWARM]
        self.alice.swarms_cache[self.bob_id] = [SWARM]

    def poll(self, session: Session) -> list[dict[str, Any]]:
        return Poller(session).poll()

    # --- Identitaet / Mnemonic ------------------------------------------------

    def test_mnemonic_generation_and_session_id(self) -> None:
        from session_python.mnemonic import decode

        mn = Session.generate_mnemonic()
        self.assertEqual(len(mn.split()), 13)
        s = Session()
        s.set_mnemonic(mn)
        self.assertEqual(s.get_mnemonic(), mn)
        self.assertTrue(s.get_session_id().startswith("05"))
        self.assertEqual(len(s.get_session_id()), 66)
        self.assertEqual(len(decode(mn)), 32)

    def test_same_mnemonic_same_session_id(self) -> None:
        mn = Session.generate_mnemonic()
        a, b = Session(), Session()
        a.set_mnemonic(mn)
        b.set_mnemonic(mn)
        self.assertEqual(a.get_session_id(), b.get_session_id())

    def test_session_id_requires_mnemonic(self) -> None:
        with self.assertRaises(ValueError):
            Session().get_session_id()

    def test_invalid_mnemonic_raises(self) -> None:
        s = Session()
        with self.assertRaises(Exception):
            s.set_mnemonic("kein gueltiges mnemonic")

    # --- Validierung beim Senden (kein Netzwerk noetig) ----------------------

    def test_send_rejects_invalid_recipient(self) -> None:
        with self.assertRaises(ValueError):
            self.alice.send_message(to="05" + "a" * 10, text="x")
        with self.assertRaises(ValueError):
            self.alice.send_message(to="06" + "a" * 64, text="x")

    def test_send_requires_mnemonic(self) -> None:
        with self.assertRaises(ValueError):
            Session().send_message(to="05" + "a" * 64, text="x")

    def test_display_name_length_validation(self) -> None:
        with self.assertRaises(ValueError):
            self.alice.set_display_name("")
        with self.assertRaises(ValueError):
            self.alice.set_display_name("x" * 65)

    # --- Empfang: Absender, Zeitstempel, Conversation -----------------------

    def test_text_message_sender_timestamp_and_type(self) -> None:
        res = self.alice.send_message(to=self.bob_id, text="Hallo Bob")
        msgs = self.poll(self.bob)
        self.assertEqual(len(msgs), 1)
        m = msgs[0]
        self.assertEqual(m["type"], "data")
        self.assertEqual(m["body"], "Hallo Bob")
        self.assertEqual(m["from"], self.alice_id)
        self.assertEqual(m["timestamp"], res["timestamp"])
        self.assertEqual(m["namespace"], 0)
        self.assertIsNotNone(m["hash"])

    def test_conversation_is_sender_for_direct_messages(self) -> None:
        self.alice.send_message(to=self.bob_id, text="a")
        m = self.poll(self.bob)[0]
        self.assertEqual(m["from"], self.alice_id)
        self.assertNotIn("conversation", m)
        self.assertIsNone(m["syncTarget"])

    def test_sender_ids_distinguishable_for_filtering(self) -> None:
        carol = make_account(self.net, "carol")
        self.alice.send_message(to=self.bob_id, text="von alice")
        carol.swarms_cache[self.bob_id] = [SWARM]
        carol.send_message(to=self.bob_id, text="von carol")
        msgs = self.poll(self.bob)
        senders = {m["from"] for m in msgs}
        self.assertEqual(len(senders), 2)
        only_alice = [m for m in msgs if m["from"] == self.alice_id]
        self.assertEqual([m["body"] for m in only_alice], ["von alice"])

    def test_last_hash_is_tracked_per_namespace(self) -> None:
        self.alice.send_message(to=self.bob_id, text="eins")
        msgs = self.poll(self.bob)
        self.assertEqual(self.bob.last_hashes[0], msgs[-1]["hash"])
        self.alice.send_message(to=self.bob_id, text="zwei")
        self.net.retrieve_params.clear()
        self.poll(self.bob)
        ns0 = [p for p in self.net.retrieve_params if p["namespace"] == 0][-1]
        self.assertEqual(ns0["lastHash"], msgs[-1]["hash"])

    def test_own_sync_copy_arrives_at_sender(self) -> None:
        self.alice.send_message(to=self.bob_id, text="sync-test")
        own = self.poll(self.alice)
        self.assertEqual(len(own), 1)
        self.assertEqual(own[0]["from"], self.alice_id)
        self.assertEqual(own[0]["syncTarget"], self.bob_id)
        self.assertEqual(own[0]["body"], "sync-test")
        self.assertEqual(self.poll(self.bob)[0]["from"], self.alice_id)

    def test_reply_to_received_message_works(self) -> None:
        self.alice.send_message(to=self.bob_id, text="Frage")
        incoming = self.poll(self.bob)[0]
        self.bob.send_message(to=incoming["from"], text="Antwort")
        reply = [m for m in self.poll(self.alice) if m.get("syncTarget") is None]
        self.assertEqual(len(reply), 1)
        self.assertEqual(reply[0]["from"], self.bob_id)
        self.assertEqual(reply[0]["body"], "Antwort")

    def test_attachment_roundtrip(self) -> None:
        payload = b"\x89PNG-fake-bytes" * 50
        self.alice.send_message(
            to=self.bob_id,
            attachments=[{"data": payload, "name": "bild.png", "content_type": "image/png"}],
        )
        m = [x for x in self.poll(self.bob) if x["attachments"]][0]
        att = m["attachments"][0]
        self.assertEqual(att["name"], "bild.png")
        self.assertEqual(att["contentType"], "image/png")
        self.assertEqual(att["size"], len(payload))
        self.assertEqual(self.bob.get_file(att), payload)

    def test_typing_indicator_received(self) -> None:
        self.alice.show_typing_indicator(self.bob_id)
        self.alice.hide_typing_indicator(self.bob_id)
        msgs = self.poll(self.bob)
        self.assertEqual([m["type"] for m in msgs], ["typing", "typing"])
        self.assertEqual([m["isTyping"] for m in msgs], [True, False])

    def test_read_receipt_received(self) -> None:
        self.alice.send_message(to=self.bob_id, text="x")
        ts = self.poll(self.bob)[0]["timestamp"]
        self.bob.mark_messages_as_read(self.alice_id, [ts])
        r = [m for m in self.poll(self.alice) if m["type"] == "receipt"]
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["targetTimestamps"], [ts])

    def test_unsend_received_for_own_message(self) -> None:
        res = self.alice.send_message(to=self.bob_id, text="weg damit")
        self.poll(self.bob)
        self.alice.delete_message(self.bob_id, res["timestamp"], res["messageHash"])
        u = [m for m in self.poll(self.bob) if m["type"] == "unsend"]
        self.assertEqual(len(u), 1)
        self.assertEqual(u[0]["targetTimestamp"], res["timestamp"])
        self.assertEqual(u[0]["author"], self.alice_id)
        self.assertEqual(u[0]["from"], self.alice_id)

    def test_delete_request_is_signed_by_owner(self) -> None:
        res = self.alice.send_message(to=self.bob_id, text="x")
        self.alice.delete_message(self.bob_id, res["timestamp"], res["messageHash"])
        self.assertEqual(len(self.net.deletes), 1)
        params = self.net.deletes[0]
        verify_key = nacl.signing.VerifyKey(self.alice.keys.ed25519.public_key)
        sig = binascii.a2b_base64(params["signature"])
        verify_key.verify(f"delete{res['messageHash']}".encode(), sig)

    def test_reaction_arrives_as_empty_data_message(self) -> None:
        self.alice.send_message(to=self.bob_id, text="x")
        ts = self.poll(self.bob)[0]["timestamp"]
        self.poll(self.alice)
        self.bob.add_reaction(ts, self.alice_id, "👍")
        msgs = self.poll(self.alice)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["type"], "data")
        self.assertEqual(msgs[0]["body"], "")

    def test_accept_request_received_as_request_response(self) -> None:
        self.bob.accept_conversation_request(self.alice_id)
        msgs = self.poll(self.alice)
        self.assertEqual(msgs[0]["type"], "request_response")
        self.assertTrue(msgs[0]["isApproved"])

    def test_screenshot_notification_is_unknown_type(self) -> None:
        self.alice.notify_screenshot_taken(self.bob_id)
        self.assertEqual(self.poll(self.bob)[0]["type"], "unknown")

    def test_message_not_addressed_to_us_is_silently_dropped(self) -> None:
        carol_id = make_account(self.net, "carol").get_session_id()
        content = Content()
        content.dataMessage.body = "fuer jemand anderen"
        padded = add_message_padding(content.SerializeToString())
        ct = encrypt_using_session_protocol(self.alice.keys, carol_id, padded)
        env = Envelope(type=Envelope.Type.SESSION_MESSAGE, timestamp=1, content=ct)
        data64 = binascii.b2a_base64(wrap_envelope(env.SerializeToString()), newline=False).decode()
        self.net.mailboxes[self.bob_id].append({"hash": "foreign", "data": data64, "ns": 0})
        self.assertEqual(self.poll(self.bob), [])

    # --- Gruppen / Closed Groups / Communities --------------------------------

    def test_no_group_management_api(self) -> None:
        names = [n for n in dir(Session) if "group" in n.lower() or "member" in n.lower()]
        self.assertEqual(names, [])

    def test_no_group_or_member_fields_read_by_poller(self) -> None:
        src = inspect.getsource(Poller)
        self.assertNotIn("closedGroup", src)
        self.assertNotIn("group", src.lower())

    def test_send_has_no_quote_or_group_parameter(self) -> None:
        params = list(inspect.signature(Session.send_message).parameters)
        self.assertEqual(params, ["self", "to", "text", "attachments"])

    def test_no_edit_api(self) -> None:
        self.assertFalse(any("edit" in n.lower() for n in dir(Session)))

    # --- SOGS / Open Groups ---------------------------------------------------

    def test_sogs_signature_verifies_with_documented_scheme(self) -> None:
        server_pk = binascii.hexlify(bytes(range(32))).decode()
        nonce = bytes(range(16))
        ts = 1765800000
        body = '{"data":"x"}'
        sig = self.alice.sign_sogs_request(server_pk, ts, "/room/x/messages", nonce, "POST", body)
        to_sign = (
            binascii.unhexlify(server_pk) + nonce + str(ts).encode() + b"POST"
            + b"/room/x/messages" + hashlib.blake2b(body.encode(), digest_size=64).digest()
        )
        nacl.signing.VerifyKey(self.alice.keys.ed25519.public_key).verify(to_sign, sig)

    def test_sogs_request_headers(self) -> None:
        captured: dict[str, Any] = {}

        def fake(**kwargs):
            captured.update(kwargs)
            return {"ok": True}

        self.alice.network.sogs_request = fake
        server_pk = binascii.hexlify(bytes(range(32))).decode()
        out = self.alice.send_sogs_request("http://sogs.example", server_pk, "/room/x/messages", "POST", "{}")
        self.assertEqual(out, {"ok": True})
        h = captured["headers"]
        self.assertTrue(h["X-SOGS-Pubkey"].startswith("00"))
        self.assertEqual(h["Content-Type"], "application/json")
        for key in ("X-SOGS-Timestamp", "X-SOGS-Nonce", "X-SOGS-Signature"):
            self.assertIn(key, h)

    def test_sogs_blinding_and_message_encoding_not_implemented(self) -> None:
        with self.assertRaises(NotImplementedError):
            self.alice.blind_session_id("00" * 32)
        with self.assertRaises(NotImplementedError):
            self.alice.encode_sogs_message("text")

    # --- Attachments / Profile Krypto ----------------------------------------

    def test_attachment_crypto_roundtrip_and_tamper_detection(self) -> None:
        data = b"hallo welt" * 10
        enc = encrypt_attachment(data)
        self.assertEqual(decrypt_attachment(enc["ciphertext"], enc["key"], enc["digest"], len(data)), data)
        tampered = bytearray(enc["ciphertext"])
        tampered[20] ^= 0x01
        with self.assertRaises(ValueError):
            decrypt_attachment(bytes(tampered), enc["key"], enc["digest"], len(data))

    def test_profile_gcm_roundtrip(self) -> None:
        import os

        key = os.urandom(32)
        blob = encrypt_profile(b"avatar", key)
        self.assertEqual(decrypt_profile(blob, key), b"avatar")
        with self.assertRaises(ValueError):
            decrypt_profile(blob, os.urandom(32))

    def test_download_avatar_rejects_foreign_host(self) -> None:
        with self.assertRaises(ValueError):
            self.alice.download_avatar({"url": "http://evil.example/x", "key": b""})

    # --- Netzwerk-Konfiguration ----------------------------------------------

    def test_proxy_socks5_normalized_to_socks5h(self) -> None:
        net = SessionNetwork(proxy="socks5://user:pw@127.0.0.1:9050")
        self.assertTrue(net.session.proxies["https"].startswith("socks5h://"))

    def test_no_proxy_by_default(self) -> None:
        self.assertEqual(SessionNetwork().session.proxies, {})


if __name__ == "__main__":
    unittest.main()
