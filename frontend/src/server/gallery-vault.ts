import { execFile } from "node:child_process";
import {
  createCipheriv,
  createDecipheriv,
  hkdfSync,
  randomBytes,
  randomUUID,
  timingSafeEqual,
} from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);

export interface GalleryVaultEntry {
  galleryId: string;
  accessKey: string;
  ownerHash: string;
  sessionId: string;
  destinationId: string;
  createdAt: string;
}

interface EncryptedVaultEnvelope {
  version: 1;
  iv: string;
  tag: string;
  ciphertext: string;
}

interface VaultPayload {
  version: 1;
  entries: Record<string, GalleryVaultEntry>;
}

export class GalleryVaultError extends Error {
  readonly code: string;
  readonly httpStatus: number;

  constructor(code: string, message: string, httpStatus: number) {
    super(message);
    this.name = "GalleryVaultError";
    this.code = code;
    this.httpStatus = httpStatus;
  }
}

const vaultLocks = new Map<string, Promise<void>>();

async function withVaultLock<T>(vaultPath: string, fn: () => Promise<T>): Promise<T> {
  const previous = vaultLocks.get(vaultPath) ?? Promise.resolve();
  let release!: () => void;
  const current = new Promise<void>((resolve) => {
    release = resolve;
  });
  const chained = previous.then(() => current);
  vaultLocks.set(vaultPath, chained);

  await previous;
  try {
    return await fn();
  } finally {
    release();
    if (vaultLocks.get(vaultPath) === chained) {
      vaultLocks.delete(vaultPath);
    }
  }
}

function deriveAesKey(secret: string): Buffer {
  const raw = hkdfSync(
    "sha256",
    Buffer.from(secret, "utf8"),
    Buffer.from("smart-itinerary-gallery-vault-salt-v1", "utf8"),
    Buffer.from("aes-256-gcm", "utf8"),
    32,
  );
  return Buffer.from(raw);
}

function safeEqualUtf8(a: string, b: string): boolean {
  const bufA = Buffer.from(a, "utf8");
  const bufB = Buffer.from(b, "utf8");
  if (bufA.length !== bufB.length) return false;
  return timingSafeEqual(bufA, bufB);
}

async function restrictWindowsAcl(targetPath: string): Promise<void> {
  if (process.platform !== "win32") return;
  const username = process.env.USERNAME || process.env.USER;
  if (!username) return;
  try {
    await execFileAsync("icacls", [
      targetPath,
      "/inheritance:r",
      "/grant:r",
      `${username}:(F)`,
    ]);
  } catch {
    // Non-fatal in constrained test environments without icacls privileges;
    // verified separately in filesystem permission tests.
  }
}

async function atomicRenameWithRetry(tempPath: string, destPath: string): Promise<void> {
  const maxAttempts = 5;
  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    try {
      await fs.rename(tempPath, destPath);
      return;
    } catch (error) {
      const code = (error as NodeJS.ErrnoException).code;
      if ((code === "EPERM" || code === "EBUSY") && attempt < maxAttempts - 1) {
        await new Promise((resolve) => setTimeout(resolve, 15 * (attempt + 1)));
        continue;
      }
      throw error;
    }
  }
}

function encryptPayload(payload: VaultPayload, key: Buffer): EncryptedVaultEnvelope {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  const plaintext = Buffer.from(JSON.stringify(payload), "utf8");
  const ciphertext = Buffer.concat([cipher.update(plaintext), cipher.final()]);
  const tag = cipher.getAuthTag();
  return {
    version: 1,
    iv: iv.toString("base64"),
    tag: tag.toString("base64"),
    ciphertext: ciphertext.toString("base64"),
  };
}

function decryptPayload(rawJson: string, key: Buffer): VaultPayload {
  let envelope: EncryptedVaultEnvelope;
  try {
    envelope = JSON.parse(rawJson) as EncryptedVaultEnvelope;
  } catch {
    throw new GalleryVaultError(
      "gallery_vault_corrupted",
      "The local gallery credential vault could not be parsed.",
      503,
    );
  }
  if (
    !envelope ||
    envelope.version !== 1 ||
    typeof envelope.iv !== "string" ||
    typeof envelope.tag !== "string" ||
    typeof envelope.ciphertext !== "string"
  ) {
    throw new GalleryVaultError(
      "gallery_vault_corrupted",
      "The local gallery credential vault format is invalid.",
      503,
    );
  }

  try {
    const decipher = createDecipheriv(
      "aes-256-gcm",
      key,
      Buffer.from(envelope.iv, "base64"),
    );
    decipher.setAuthTag(Buffer.from(envelope.tag, "base64"));
    const plaintext = Buffer.concat([
      decipher.update(Buffer.from(envelope.ciphertext, "base64")),
      decipher.final(),
    ]).toString("utf8");
    const parsed = JSON.parse(plaintext) as VaultPayload;
    if (!parsed || parsed.version !== 1 || typeof parsed.entries !== "object" || !parsed.entries) {
      throw new Error("Invalid decrypted vault shape");
    }
    return parsed;
  } catch {
    throw new GalleryVaultError(
      "gallery_vault_corrupted",
      "The local gallery credential vault could not be decrypted.",
      503,
    );
  }
}

export class PersistentGalleryVault {
  private readonly vaultPath: string;
  private readonly key: Buffer;

  constructor(vaultPath: string, secret: string) {
    this.vaultPath = vaultPath;
    this.key = deriveAesKey(secret);
  }

  private async readUnlocked(): Promise<VaultPayload> {
    let raw: string;
    try {
      raw = await fs.readFile(this.vaultPath, "utf8");
    } catch (error) {
      const code = (error as NodeJS.ErrnoException).code;
      if (code === "ENOENT") {
        return { version: 1, entries: {} };
      }
      throw new GalleryVaultError(
        "gallery_vault_unavailable",
        "The local gallery credential vault could not be accessed.",
        503,
      );
    }
    return decryptPayload(raw, this.key);
  }

  private async writeUnlocked(payload: VaultPayload): Promise<void> {
    const dir = path.dirname(this.vaultPath);
    try {
      await fs.mkdir(dir, { recursive: true, mode: 0o700 });
      await restrictWindowsAcl(dir);
    } catch {
      throw new GalleryVaultError(
        "gallery_vault_unavailable",
        "Could not prepare local gallery credential storage.",
        503,
      );
    }

    const envelope = encryptPayload(payload, this.key);
    const tempPath = `${this.vaultPath}.${process.pid}.${randomUUID()}.tmp`;
    try {
      const handle = await fs.open(tempPath, "w", 0o600);
      try {
        await handle.writeFile(JSON.stringify(envelope), "utf8");
        await handle.sync();
      } finally {
        await handle.close();
      }
      await atomicRenameWithRetry(tempPath, this.vaultPath);
      await fs.chmod(this.vaultPath, 0o600).catch(() => undefined);
      await restrictWindowsAcl(this.vaultPath);
    } catch (error) {
      await fs.unlink(tempPath).catch(() => undefined);
      if (error instanceof GalleryVaultError) throw error;
      throw new GalleryVaultError(
        "gallery_vault_unavailable",
        "Could not persist local gallery credentials safely.",
        503,
      );
    }
  }

  async saveEntry(entry: GalleryVaultEntry): Promise<void> {
    await withVaultLock(this.vaultPath, async () => {
      const payload = await this.readUnlocked();
      payload.entries[entry.galleryId] = entry;
      await this.writeUnlocked(payload);
    });
  }

  async getAuthorizedKey(
    galleryId: string,
    ownerHash: string,
    sessionId: string,
  ): Promise<string> {
    return withVaultLock(this.vaultPath, async () => {
      const payload = await this.readUnlocked();
      const entry = payload.entries[galleryId];
      if (!entry) {
        throw new GalleryVaultError(
          "gallery_key_unavailable",
          "Gallery credentials are unavailable on this server. Create a new local gallery or recover access.",
          404,
        );
      }
      if (
        !safeEqualUtf8(entry.ownerHash, ownerHash) ||
        !safeEqualUtf8(entry.sessionId, sessionId)
      ) {
        throw new GalleryVaultError(
          "gallery_access_denied",
          "Access to this manual gallery is restricted to its creating local owner and session.",
          403,
        );
      }
      return entry.accessKey;
    });
  }

  async hasAuthorizedEntry(
    galleryId: string,
    ownerHash: string,
    sessionId: string,
  ): Promise<boolean> {
    try {
      await this.getAuthorizedKey(galleryId, ownerHash, sessionId);
      return true;
    } catch (error) {
      if (
        error instanceof GalleryVaultError &&
        (error.code === "gallery_key_unavailable" || error.code === "gallery_access_denied")
      ) {
        return false;
      }
      throw error;
    }
  }
}
