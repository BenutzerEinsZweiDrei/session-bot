/**
 * HTTP bridge between the Python bot and the Session Web client.
 *
 * Binds to 127.0.0.1 only. Every endpoint except /health requires
 * `Authorization: Bearer <token>` where the token comes from
 * SESSION_SIDECAR_TOKEN or the file <dataDir>/token (created with mode 0600).
 * No message contents, mnemonics or passwords are logged.
 */
import http from 'node:http';
import { randomBytes } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

import { SessionClient } from 'session-web/src/client/client.ts';
import { openSession, dataDir, tokenFingerprint } from './client.ts';
import { EventHub, ClientWatcher } from './events.ts';

const HOST = '127.0.0.1';
const PORT = Number(process.env.SESSION_SIDECAR_PORT || 8797);

const log = (level: string, msg: string) => {
  const line = `[${new Date().toISOString()}] ${level.toUpperCase()} ${msg}`;
  if (level === 'error') console.error(line);
  else console.log(line);
};

// --- auth token ---------------------------------------------------------------
function loadToken(): string {
  const fromEnv = process.env.SESSION_SIDECAR_TOKEN?.trim();
  if (fromEnv) return fromEnv;
  const file = path.join(dataDir(), 'token');
  const existing = readSecret(file);
  if (existing) return existing;
  const generated = randomBytes(32).toString('hex');
  fs.writeFileSync(file, generated, { mode: 0o600 });
  try {
    fs.chmodSync(file, 0o600);
  } catch {
    /* best effort */
  }
  return generated;
}
function readSecret(file: string): string | undefined {
  try {
    return fs.readFileSync(file, 'utf8').trim() || undefined;
  } catch {
    return undefined;
  }
}
const TOKEN = loadToken();
log('info', `auth token ready (fingerprint ${tokenFingerprint(TOKEN)}); set SESSION_SIDECAR_TOKEN to override`);

// --- client lifecycle -----------------------------------------------------------
let client: SessionClient | null = null;
let createdAccount = false;
let connecting: Promise<SessionClient> | null = null;

const hub = new EventHub();
const watcher = new ClientWatcher(hub);

async function ensureClient(): Promise<SessionClient> {
  if (client) return client;
  if (!connecting) {
    connecting = (async () => {
      const handle = await openSession(log);
      client = handle.client;
      createdAccount = handle.createdAccount;
      watcher.prime(client);
      watcher.attach(client);
      return client;
    })().finally(() => {
      connecting = null;
    });
  }
  return connecting;
}

async function disconnect(): Promise<void> {
  const c = client;
  client = null;
  if (c) await c.stop();
}

function mapMessage(m: any) {
  return {
    id: m.id,
    conversation_id: m.convoId,
    author: m.author,
    outgoing: Boolean(m.outgoing),
    sent_at: m.sentAt,
    received_at: m.receivedAt,
    kind: m.kind,
    body: m.body ?? null,
    status: m.status ?? null,
    expires_at: m.expiresAt ?? null,
  };
}

function groupSummary(g: any, describe: any, membersOf: (id: string) => Array<any>) {
  const d = describe(g.id);
  const members = membersOf(g.id) ?? [];
  return {
    id: g.id,
    name: g.name ?? null,
    description: g.info?.description ?? null,
    admin: Boolean(g.adminSeed),
    member_count: members.length,
    members: members.map((m: any) => ({
      session_id: m.sessionId,
      name: m.name ?? null,
      admin: Boolean(m.admin),
    })),
    invite_pending: Boolean(g.invitePending),
    kicked: Boolean(g.kicked),
    destroyed: Boolean(g.destroyed),
    pending: d?.pending ?? g.invitePending,
  };
}

function statusPayload() {
  return {
    connected: client !== null,
    net_status: client ? (client as any).netStatus ?? 'unknown' : 'disconnected',
    session_id: client ? client.sessionId : null,
    account_created: createdAccount,
    groups: client ? client.groups.all().length : 0,
    sse_subscribers: hub.size,
  };
}

// --- HTTP plumbing ---------------------------------------------------------------
function sendJson(res: http.ServerResponse, status: number, body: unknown): void {
  const payload = JSON.stringify(body);
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
  res.end(payload);
}
function sendError(res: http.ServerResponse, status: number, message: string): void {
  sendJson(res, status, { error: { code: status, message: String(message).slice(0, 300) } });
}
function authorized(req: http.IncomingMessage): boolean {
  const header = req.headers.authorization ?? '';
  return header === `Bearer ${TOKEN}`;
}
async function readJsonBody(req: http.IncomingMessage): Promise<any> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > 64 * 1024) throw new Error('request body too large');
    chunks.push(chunk as Buffer);
  }
  const raw = Buffer.concat(chunks).toString('utf8').trim();
  return raw ? JSON.parse(raw) : {};
}

const routes: Record<string, (req: http.IncomingMessage, res: http.ServerResponse, url: URL) => Promise<void>> = {
  'GET /health': async (_req, res) => {
    sendJson(res, 200, { ok: true });
  },
  'POST /v1/connect': async (_req, res) => {
    await ensureClient();
    sendJson(res, 200, statusPayload());
  },
  'POST /v1/disconnect': async (_req, res) => {
    await disconnect();
    sendJson(res, 200, statusPayload());
  },
  'GET /v1/status': async (_req, res) => {
    sendJson(res, 200, statusPayload());
  },
  'GET /v1/groups': async (_req, res) => {
    const c = await ensureClient();
    const groups = c.groups.all().map((g: any) =>
      groupSummary(g, (id: string) => c.groups.describe(id), (id: string) => c.groups.membersOf(id)),
    );
    sendJson(res, 200, { groups });
  },
  'GET /v1/messages': async (req, res, url) => {
    const c = await ensureClient();
    const conversationId = url.searchParams.get('conversation_id') ?? '';
    if (!conversationId) return sendError(res, 400, 'conversation_id is required');
    const limit = Math.min(Number(url.searchParams.get('limit') ?? '100') || 100, 500);
    const messages = c.getMessages(conversationId).slice(-limit).map(mapMessage);
    sendJson(res, 200, { messages });
  },
  'POST /v1/messages': async (req, res) => {
    const c = await ensureClient();
    const body = await readJsonBody(req);
    const convo = String(body.conversation_id ?? '').trim();
    const text = String(body.body ?? '').trim();
    if (!convo) return sendError(res, 400, 'conversation_id is required');
    if (!/^(05|03|00)[0-9a-f]{64}$/i.test(convo)) {
      return sendError(res, 400, 'conversation_id must be a 66-character hex session or group id starting with 05/03/00');
    }
    if (!text) return sendError(res, 400, 'body must not be empty');
    if (text.length > 2000) return sendError(res, 400, 'body exceeds 2000 characters');
    try {
      const msg = await c.sendMessage(convo, { body: text });
      sendJson(res, 200, { message: mapMessage(msg) });
    } catch (e: unknown) {
      const message = String((e as Error)?.message ?? e);
      log('warn', `send to ${convo.slice(0, 10)}... failed: ${message}`);
      sendError(res, 502, `failed to send: ${message}`);
    }
  },
  'GET /v1/contacts': async (_req, res) => {
    const c = await ensureClient();
    const contacts = c.contactList().map((convo: any) => ({
      id: convo.id,
      name: safeName(c, convo),
      unread: convo.unread ?? 0,
      last_activity: convo.lastActivity ?? null,
    }));
    sendJson(res, 200, { contacts });
  },
  'GET /v1/events': async (_req, res) => {
    res.writeHead(200, {
      'content-type': 'text/event-stream',
      'cache-control': 'no-store',
      connection: 'keep-alive',
      'x-accel-buffering': 'no',
    });
    res.write('retry: 3000\n\n');
    res.write(': connected\n\n');
    hub.add(res);
  },
};

function safeName(c: SessionClient, convo: any): string {
  try {
    return (c as any).displayName?.(convo.id) ?? convo.name ?? convo.nickname ?? convo.id;
  } catch {
    return convo.name ?? convo.id;
  }
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url ?? '/', `http://${HOST}`);
  const key = `${req.method} ${url.pathname}`;
  const handler = routes[key];
  try {
    if (url.pathname !== '/health' && !authorized(req)) {
      return sendError(res, 401, 'unauthorized: missing or invalid bearer token');
    }
    if (!handler) return sendError(res, 404, 'not found');
    await handler(req, res, url);
  } catch (e: unknown) {
    const message = String((e as Error)?.message ?? e);
    log('error', `${key} failed: ${message}`);
    if (!res.headersSent) sendError(res, 500, message);
    else res.end();
  }
});

server.listen(PORT, HOST, () => {
  log('info', `session-sidecar listening on http://${HOST}:${PORT}`);
  // Pre-connect so the first API call is not blocked by account setup.
  ensureClient().catch((e) => log('error', `initial connect failed: ${String((e as Error)?.message ?? e)}`));
});

for (const sig of ['SIGINT', 'SIGTERM'] as const) {
  process.on(sig, () => {
    log('info', `${sig} received, shutting down`);
    server.close(() => process.exit(0));
    disconnect().finally(() => process.exit(0));
    setTimeout(() => process.exit(0), 5000).unref();
  });
}
