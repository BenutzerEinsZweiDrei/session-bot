/**
 * Server-sent events hub. Watches the Session client for changes and
 * forwards them to subscribed HTTP clients.
 *
 * The Session Web client has no per-message callbacks, only a coarse
 * `subscribe(fn)` change notifier, so this module diffs conversation state
 * after every notification and emits:
 *   { type: 'status',       net_status }
 *   { type: 'conversation', id, unread, active }
 *   { type: 'message',      conversation_id, message: {...} }
 *
 * Messages that already existed when the watcher was attached are treated as
 * seen and are not re-emitted.
 */
import type { SessionClient } from 'session-web/src/client/client.ts';

export interface SseClient {
  write(chunk: string): boolean;
  end(): void;
  on(event: 'close' | 'error', cb: () => void): void;
}

export interface EventEnvelope {
  type: string;
  [key: string]: unknown;
}

const HEARTBEAT_MS = 25_000;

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

export class EventHub {
  private readonly clients = new Set<SseClient>();
  private heartbeat: ReturnType<typeof setInterval> | null = null;

  add(res: SseClient): void {
    this.clients.add(res);
    if (!this.heartbeat) {
      this.heartbeat = setInterval(() => {
        for (const c of this.clients) c.write(': hb\n\n');
      }, HEARTBEAT_MS);
      this.heartbeat.unref?.();
    }
    const drop = () => this.clients.delete(res);
    res.on('close', drop);
    res.on('error', drop);
  }

  broadcast(event: EventEnvelope): void {
    const payload = `data: ${JSON.stringify(event)}\n\n`;
    for (const c of this.clients) {
      try {
        c.write(payload);
      } catch {
        this.clients.delete(c);
      }
    }
  }

  get size(): number {
    return this.clients.size;
  }
}

export class ClientWatcher {
  private readonly seen = new Set<string>();
  private readonly unread = new Map<string, number>();
  private netStatus: string | null = null;
  private primed = false;

  constructor(private readonly hub: EventHub) {}

  /** Mark everything currently known as seen; no events are emitted. */
  prime(client: SessionClient): void {
    for (const convo of client.conversationList()) {
      this.unread.set(convo.id, convo.unread ?? 0);
      for (const m of client.getMessages(convo.id)) this.seen.add(m.id);
    }
    this.netStatus = (client as any).netStatus ?? null;
    this.primed = true;
  }

  attach(client: SessionClient): void {
    client.subscribe(() => this.diff(client));
  }

  private diff(client: SessionClient): void {
    const netStatus: string = (client as any).netStatus ?? 'unknown';
    if (netStatus !== this.netStatus) {
      this.netStatus = netStatus;
      if (this.primed) this.hub.broadcast({ type: 'status', net_status: netStatus });
    }
    for (const convo of client.conversationList()) {
      const unread = convo.unread ?? 0;
      if (this.unread.get(convo.id) !== unread) {
        this.unread.set(convo.id, unread);
        if (this.primed) {
          this.hub.broadcast({
            type: 'conversation',
            id: convo.id,
            conversation_id: convo.id,
            unread,
            active: Boolean(convo.active),
          });
        }
      }
      for (const m of client.getMessages(convo.id)) {
        if (this.seen.has(m.id)) continue;
        this.seen.add(m.id);
        if (this.primed) {
          this.hub.broadcast({ type: 'message', conversation_id: convo.id, message: mapMessage(m) });
        }
      }
    }
    if (this.seen.size > 20_000) {
      this.seen.clear();
      this.primed = false;
      this.prime(client);
    }
  }
}
