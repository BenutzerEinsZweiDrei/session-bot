/**
 * Account lifecycle for the sidecar.
 *
 * The vault is persisted as a single JSON file with base64 records, written
 * atomically with mode 0600. Only the Session Web client touches the keys.
 * The vault password comes from SESSION_VAULT_PASSWORD or is generated once
 * and stored in <dataDir>/vault.pw (mode 0600). Neither the password nor any
 * mnemonic is ever logged.
 */
import { randomBytes, createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

import { sodiumReady } from 'session-web/src/core/sodium.ts';
import { Vault, type VaultBackend, type VaultHeader } from 'session-web/src/core/vault.ts';
import { WispTransport, DEFAULT_RELAYS } from 'session-web/src/core/net/wispTransport.ts';
import { SessionClient, NoAccountError } from 'session-web/src/client/client.ts';
import { seedFromMnemonic } from 'session-web/src/core/mnemonic.ts';

export type LogFn = (level: string, msg: string) => void;

export function dataDir(): string {
  const dir = process.env.SESSION_SIDECAR_DATA || path.join(dirnameOf(import.meta.url), '..', 'data');
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  return dir;
}

function dirnameOf(url: string): string {
  return path.dirname(new URL(url).pathname);
}

function readSecretFile(file: string): string | undefined {
  try {
    return fs.readFileSync(file, 'utf8').trim() || undefined;
  } catch {
    return undefined;
  }
}

function writeSecretFile(file: string, value: string): void {
  fs.writeFileSync(file, value + '\n', { mode: 0o600 });
  try {
    fs.chmodSync(file, 0o600);
  } catch {
    /* best effort on filesystems without chmod */
  }
}

/** Vault password: env wins, otherwise a generated one persisted next to the data. */
export function vaultPassword(): string {
  const fromEnv = process.env.SESSION_VAULT_PASSWORD?.trim();
  if (fromEnv) return fromEnv;
  const file = path.join(dataDir(), 'vault.pw');
  const existing = readSecretFile(file);
  if (existing) return existing;
  const generated = randomBytes(32).toString('hex');
  writeSecretFile(file, generated);
  return generated;
}

class FileBackend implements VaultBackend {
  private state: { header: VaultHeader | null; records: Record<string, string> };
  private readonly file: string;

  constructor(file: string) {
    this.file = file;
    this.state = { header: null, records: {} };
    try {
      const raw = fs.readFileSync(file, 'utf8');
      const parsed = JSON.parse(raw);
      this.state = { header: parsed.header ?? null, records: parsed.records ?? {} };
    } catch (e: unknown) {
      if ((e as NodeJS.ErrnoException).code !== 'ENOENT') throw e;
    }
  }

  private async persist(): Promise<void> {
    const tmp = `${this.file}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(this.state), { mode: 0o600 });
    fs.renameSync(tmp, this.file);
  }

  async getHeader() {
    return this.state.header;
  }
  async putHeader(h: VaultHeader) {
    this.state.header = h;
    await this.persist();
  }
  async get(id: string) {
    const v = this.state.records[id];
    return v === undefined ? undefined : Buffer.from(v, 'base64');
  }
  async put(id: string, value: Uint8Array) {
    this.state.records[id] = Buffer.from(value).toString('base64');
    await this.persist();
  }
  async putMany(entries: Array<[string, Uint8Array]>) {
    for (const [id, v] of entries) this.state.records[id] = Buffer.from(v).toString('base64');
    await this.persist();
  }
  async del(id: string) {
    delete this.state.records[id];
    await this.persist();
  }
  async destroy() {
    this.state = { header: null, records: {} };
    await this.persist();
  }
  async count() {
    return Object.keys(this.state.records).length;
  }
}

export interface SessionHandle {
  client: SessionClient;
  createdAccount: boolean;
}

/** Opens (or creates) the local vault and returns a started client. */
export async function openSession(log: LogFn): Promise<SessionHandle> {
  await sodiumReady();
  const dir = dataDir();
  const backend = new FileBackend(path.join(dir, 'vault.json'));
  const password = vaultPassword();
  const fastKdf = process.env.SESSION_SIDECAR_FAST_KDF === '1';
  const kdf = fastKdf ? { ops: 1, mem: 8 * 1024 * 1024 } : undefined;

  const exists = await Vault.exists(backend);
  const vault = exists
    ? await Vault.unlock(backend, password)
    : await Vault.create(backend, password, kdf);

  const relays = (process.env.SESSION_RELAYS ?? process.env.SESSION_RELAY ?? '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
  const makeTransport = () => new WispTransport(relays.length ? relays : [...DEFAULT_RELAYS]);

  const hooks = {
    log: (level: string, msg: string) => log(level, msg),
    isVisible: () => true,
  };

  let client: SessionClient;
  let createdAccount = false;
  try {
    client = await SessionClient.load(vault, makeTransport(), hooks);
  } catch (e: unknown) {
    if (!(e instanceof NoAccountError)) throw e;
    const mnemonic = process.env.SESSION_MNEMONIC?.trim();
    if (!mnemonic && process.env.SESSION_SIDECAR_CREATE_ACCOUNT !== '1') {
      throw new Error(
        'No Session account in this vault. Set SESSION_MNEMONIC to restore one, ' +
          'or SESSION_SIDECAR_CREATE_ACCOUNT=1 to create a throwaway account.'
      );
    }
    // Uint8Array, not a Buffer: Buffer.toJSON would bypass the vault's $b codec
    const seed = mnemonic ? seedFromMnemonic(mnemonic) : new Uint8Array(randomBytes(32));
    client = await SessionClient.createAccount(vault, makeTransport(), seed, {
      displayName: process.env.SESSION_MNEMONIC_DISPLAY_NAME || undefined,
      restoring: Boolean(mnemonic),
    }, hooks);
    createdAccount = true;
    log('info', mnemonic ? 'account restored from SESSION_MNEMONIC' : 'throwaway account created (no recovery password stored)');
  }

  client.start();
  return { client, createdAccount };
}

/** Fingerprint of a token, safe to log. */
export function tokenFingerprint(token: string): string {
  return createHash('sha256').update(token).digest('hex').slice(0, 12);
}
