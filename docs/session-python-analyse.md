# Analyse: session-python (towux/session-python) vs. Alternativen

Stand: 2026-12-15. Quelle: PyPI, GitHub (Quellcode `session_python/client.py`, `polling.py`, `network.py`, `__init__.py`).

## Einordnung

| Bibliothek | Typ | Status |
|---|---|---|
| `session-python` (towux) | Reiner Python-Port von @session.js | v1.0.5 (2026-07), 1 Star, kein offizielles Session-Projekt |
| `libsession-python` (session-foundation) | Python-Bindings fuer libsession-util (C++) | offiziell, aber Fokus auf Account/Config-Verwaltung, kein Messaging-Client |
| `sessionpy-messenger` (sessionpy) | Python-Port (GPL-3.0) | v0.1.0, sehr neu |
| `session-cli` | Wrapper um Session Desktop | kein Headless-Bot |

Gewaehlte Basis: **session-python** (wie vom Auftraggeber vorgegeben), mit bewusster Kenntnis der Einschränkungen.

## Verfuegbare API (verifiziert am Quellcode)

Klasse `Session(proxy: str | None = None)`:
- `set_mnemonic(mnemonic, display_name=None)`, `get_session_id()`, `generate_mnemonic()` (staticmethod), Context-Manager (`with Session() as s`)
- `send_message(to, text=None, attachments=[{data, name, content_type}])` → `{messageHash, syncMessageHash, timestamp}`
  - `to` muss 66 Zeichen, Prefix `05` sein (Validierung im Client, sonst ValueError)
- Attachments: Upload via `http://filev2.getsession.org/file`, AES-CBC+HMAC, `get_file(att_ptr)` zum Download
- Reactions: `add_reaction(message_timestamp, message_author, emoji)`, `remove_reaction(...)`
- Typing: `show_typing_indicator(conversation)`, `hide_typing_indicator(conversation)`
- Read Receipts: `mark_messages_as_read(conversation, timestamps, read_at=None)`
- Unsend: `delete_message(conversation, timestamp, hash_val)`, `delete_messages([...])`
- Profil: `set_display_name`, `set_avatar(data)`, `download_avatar(avatar)`
- SOGS (nur Signierung): `sign_sogs_request(...)`, `send_sogs_request(host, server_pk, endpoint, method, body)`
- Sonstige: `accept_conversation_request`, `notify_screenshot_taken`, `notify_media_saved`

Klasse `Poller(session, namespaces=[0,2,3,4,5])`, Methode `poll() -> list[dict]`:
- Rueckgabe-Dict: `hash, namespace, timestamp, from, type, body, attachments[], syncTarget`
- `type`: `data` | `typing` | `unsend` | `receipt` | `request_response` | `unknown`
- Polling-basiert (kein WebSocket/Push). Fehlerhafte Einzelnachrichten werden still verschluckt.
- `last_hashes` wird pro Namespace verwaltet (Dedup via lastHash).

Netzwerk: Seeds `seed1..3.getsession.org` (HTTP), Storage-Nodes via HTTPS mit self-signed Zertifikaten (`verify=False`), Proxy via `socks5h://`/`http://`.

## Nicht vorhandene / eingeschraenkte Funktionen

1. **Keine Gruppenverwaltung** — keine Gruppeninfos, keine Mitgliederliste, kein Erstellen/Beitreten.
   Polling-Namespaces 2–5 existieren, sind aber im Code nicht semantisch dokumentiert.
   => CLI-Befehl `groups` und Gruppen-Features können nur manuell konfigurierte IDs (config/groups.yml) verwenden.
2. **Keine Open-Group-/Community-Nachrichten** — `blind_session_id()` und `encode_sogs_message()` werfen `NotImplementedError`.
3. **Kein Nachrichten-Edit** — nur Unsend (`delete_message`).
4. **Kein Mitglieder-Beitritts-Event** — Welcome-Modul kann nicht auf Gruppenbeitritte reagieren; nur auf eingehende DMs.
5. **Kein Echtzeit-Push** — nur Polling (Intervall wählbar, Standard 5s).
6. **Fehlerbehandlung** — Poller verschluckt Decrypt-Fehler still; Netzwerkfehler nur als Exceptions aus `poll()`.
7. **Swarm-Cache** ist flüchtig (In-Memory); Neustart = erneute Swarm-Aufloesung.
8. **Attachments** laufen ueber unverschluesseltes HTTP zum File-Server (Inhalte sind aber E2E-verschluesselt).
9. **Empfangsbestätigungen** existieren, aber keine Empfangsgarantie; Nachrichten koennen doppelt ankommen → Deduplizierung per `hash`/`timestamp` noetig (Phase 2, SQLite).

## Konsequenzen fuer die Architektur

- `SessionBotClient.poll_once()` liefert rohe Dicts; `core/events.py` normalisiert sie zu Events.
- Gruppenfeatures werden als "manuell konfigurierte Ziele" umgesetzt, nicht über Discovery.
- Welcome/Nightmode/Scheduler arbeiten auf DM- bzw. konfigurierter Basis.
- Automoderation greift auf `data`-Messages; Reactions/Receipts werden ignoriert.
- Alle Netzwerkzugriffe brauchen Seed-Node-Erreichbarkeit — ohne Netz kein Bot.

## Offene Risiken

- Paket ist jung und ohne grosse Nutzerbasis; API kann sich aendern → Version in requirements.txt gepinnt (`==1.0.5`).
- Mnemonic = Vollzugriff auf den Account; muss via `SESSION_MNEMONIC` (env) oder `config/secrets.yml` (gitignored, chmod 600) bereitgestellt werden. Niemals im Code oder in Git.
