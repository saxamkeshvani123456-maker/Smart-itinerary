import { execFile } from "node:child_process";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";
import { afterEach, describe, expect, it } from "vitest";
import {
  BffConfigurationError,
  getServerConfig,
  requireGalleryVaultSecret,
  requireItineraryAccessKey,
} from "@/server/config";
import {
  GalleryVaultError,
  PersistentGalleryVault,
} from "@/server/gallery-vault";
import { redactSensitiveText } from "@/server/logger";
import {
  assertAllowedQueryParams,
  assertValidHostAndOrigin,
  assertValidUuid,
  BffSecurityError,
  CSRF_HEADER_NAME,
  CSRF_HEADER_VALUE,
  getOrCreateSession,
  readExistingSessionId,
} from "@/server/security";

const execFileAsync = promisify(execFile);
const tempDirs: string[] = [];

async function makeTempDir(): Promise<string> {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), "si-vault-test-"));
  tempDirs.push(dir);
  return dir;
}

afterEach(async () => {
  while (tempDirs.length > 0) {
    const dir = tempDirs.pop();
    if (dir) {
      await fs.rm(dir, { recursive: true, force: true }).catch(() => undefined);
    }
  }
});

describe("Server configuration validation", () => {
  it("uses safe loopback defaults and rejects external backend URLs", () => {
    const cfg = getServerConfig({
      ITINERARY_ACCESS_KEY: "test-itinerary-secret-key",
      BFF_GALLERY_SECRET: "super-secret-vault-key-32-chars!!",
    });
    expect(cfg.backendUrl).toBe("http://127.0.0.1:8000");
    expect(cfg.planTimeoutMs).toBe(300_000);
    expect(cfg.hydrationConcurrency).toBe(4);

    expect(() =>
      getServerConfig({ SMART_ITINERARY_BACKEND_URL: "https://example.com" }),
    ).toThrowError(BffConfigurationError);

    expect(() =>
      getServerConfig({ BFF_GALLERY_VAULT_PATH: "public/vault.enc.json" }),
    ).toThrowError(BffConfigurationError);
  });

  it("fails safely when required keys are missing", () => {
    const cfg = getServerConfig({});
    expect(() => requireItineraryAccessKey(cfg)).toThrowError(
      BffConfigurationError,
    );
    expect(() => requireGalleryVaultSecret(cfg)).toThrowError(
      BffConfigurationError,
    );
  });
});

describe("Host, Origin, CSRF, and parameter guards", () => {
  const cfg = getServerConfig({
    ITINERARY_ACCESS_KEY: "owner-key-1",
    BFF_GALLERY_SECRET: "super-secret-vault-key-32-chars!!",
  });

  it("rejects non-loopback Host headers", () => {
    const req = new Request("http://127.0.0.1:3000/api/bff/health", {
      headers: { host: "evil.example:3000" },
    });
    expect(() => assertValidHostAndOrigin(req, cfg)).toThrowError(
      BffSecurityError,
    );
  });

  it("rejects mutations missing Origin, with foreign Origin, or missing CSRF header", () => {
    const noOrigin = new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
      method: "POST",
      headers: { host: "127.0.0.1:3000", [CSRF_HEADER_NAME]: CSRF_HEADER_VALUE },
    });
    expect(() => assertValidHostAndOrigin(noOrigin, cfg)).toThrowError(
      /Origin/,
    );

    const foreignOrigin = new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
      method: "POST",
      headers: {
        host: "127.0.0.1:3000",
        origin: "https://attacker.example",
        [CSRF_HEADER_NAME]: CSRF_HEADER_VALUE,
      },
    });
    expect(() => assertValidHostAndOrigin(foreignOrigin, cfg)).toThrowError(
      BffSecurityError,
    );

    const noCsrf = new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
      method: "POST",
      headers: {
        host: "127.0.0.1:3000",
        origin: "http://127.0.0.1:3000",
      },
    });
    expect(() => assertValidHostAndOrigin(noCsrf, cfg)).toThrowError(
      /verification header/,
    );

    const valid = new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
      method: "POST",
      headers: {
        host: "127.0.0.1:3000",
        origin: "http://127.0.0.1:3000",
        [CSRF_HEADER_NAME]: CSRF_HEADER_VALUE,
      },
    });
    expect(() => assertValidHostAndOrigin(valid, cfg)).not.toThrow();
  });

  it("blocks path traversal IDs and unexpected query parameters", () => {
    expect(() => assertValidUuid("../etc/passwd", "gallery_id")).toThrowError(
      BffSecurityError,
    );
    expect(() =>
      assertAllowedQueryParams(
        new URL("http://127.0.0.1:3000/api/bff/health?debug=1"),
        new Set(),
      ),
    ).toThrowError(BffSecurityError);
  });

  it("issues and verifies signed HttpOnly local session cookies", () => {
    const req = new Request("http://127.0.0.1:3000/api/bff/manual/galleries");
    const { sessionId, setCookieHeader } = getOrCreateSession(req, cfg);
    expect(setCookieHeader).toContain("HttpOnly");
    expect(setCookieHeader).toContain("SameSite=Lax");

    const cookiePair = setCookieHeader!.split(";")[0]!;
    const reqWithCookie = new Request("http://127.0.0.1:3000/api/bff/manual/galleries", {
      headers: { cookie: cookiePair },
    });
    expect(readExistingSessionId(reqWithCookie, cfg)).toBe(sessionId);

    const tampered = new Request("http://127.0.0.1:3000/api/bff/manual/galleries", {
      headers: { cookie: `${cookiePair}tampered` },
    });
    expect(readExistingSessionId(tampered, cfg)).toBeNull();
  });
});

describe("PersistentGalleryVault encryption, concurrency, ACL, and recovery", () => {
  const secret = "test-gallery-vault-secret-32-chars!";

  it("persists encrypted credentials across restarts and isolates owners/sessions", async () => {
    const dir = await makeTempDir();
    const vaultPath = path.join(dir, "vault.enc.json");
    const galleryId = "11111111-1111-4111-8111-111111111111";

    const vault1 = new PersistentGalleryVault(vaultPath, secret);
    await vault1.saveEntry({
      galleryId,
      accessKey: "raw-gallery-secret-key-xyz",
      ownerHash: "owner-a",
      sessionId: "session-1",
      destinationId: "dest-1",
      createdAt: "2026-12-17T06:00:00Z",
    });

    // Verify plaintext key is encrypted at rest
    const onDisk = await fs.readFile(vaultPath, "utf8");
    expect(onDisk).not.toContain("raw-gallery-secret-key-xyz");

    // Verify Windows ACL restriction if running on Windows
    if (process.platform === "win32") {
      const { stdout } = await execFileAsync("icacls", [vaultPath]);
      const username = process.env.USERNAME || process.env.USER || "";
      expect(stdout.toLowerCase()).toContain(username.toLowerCase());
      expect(stdout).not.toContain("Everyone:");
    }

    // Reconstruct vault instance (simulating server restart)
    const vault2 = new PersistentGalleryVault(vaultPath, secret);
    const key = await vault2.getAuthorizedKey(galleryId, "owner-a", "session-1");
    expect(key).toBe("raw-gallery-secret-key-xyz");

    // Cross-owner and cross-session denied
    await expect(
      vault2.getAuthorizedKey(galleryId, "owner-b", "session-1"),
    ).rejects.toMatchObject({ code: "gallery_access_denied", httpStatus: 403 });

    await expect(
      vault2.getAuthorizedKey(galleryId, "owner-a", "session-2"),
    ).rejects.toMatchObject({ code: "gallery_access_denied", httpStatus: 403 });
  });

  it("handles concurrent updates without losing entries", async () => {
    const dir = await makeTempDir();
    const vaultPath = path.join(dir, "concurrent.enc.json");
    const vault = new PersistentGalleryVault(vaultPath, secret);

    const ids = Array.from({ length: 8 }, (_, i) =>
      `00000000-0000-4000-8000-00000000000${i}`,
    );

    await Promise.all(
      ids.map((id, idx) =>
        vault.saveEntry({
          galleryId: id,
          accessKey: `secret-${idx}`,
          ownerHash: "owner-a",
          sessionId: "session-1",
          destinationId: `dest-${idx}`,
          createdAt: "2026-12-17T06:00:00Z",
        }),
      ),
    );

    for (let i = 0; i < ids.length; i++) {
      const stored = await vault.getAuthorizedKey(ids[i]!, "owner-a", "session-1");
      expect(stored).toBe(`secret-${i}`);
    }
  });

  it("handles missing and corrupted vault safely without recreating galleries", async () => {
    const dir = await makeTempDir();
    const missingVault = new PersistentGalleryVault(
      path.join(dir, "missing.enc.json"),
      secret,
    );
    await expect(
      missingVault.getAuthorizedKey(
        "22222222-2222-4222-8222-222222222222",
        "owner-a",
        "session-1",
      ),
    ).rejects.toMatchObject({ code: "gallery_key_unavailable", httpStatus: 404 });

    const corruptPath = path.join(dir, "corrupt.enc.json");
    await fs.writeFile(corruptPath, "{not-valid-encrypted-json", "utf8");
    const corruptVault = new PersistentGalleryVault(corruptPath, secret);
    await expect(
      corruptVault.getAuthorizedKey(
        "22222222-2222-4222-8222-222222222222",
        "owner-a",
        "session-1",
      ),
    ).rejects.toBeInstanceOf(GalleryVaultError);
    // Corrupt file must remain untouched rather than silently wiped
    expect(await fs.readFile(corruptPath, "utf8")).toBe("{not-valid-encrypted-json");

    // Valid vault read with an incorrect secret rejects with 503 gallery_vault_corrupted and preserves file
    const validVaultPath = path.join(dir, "valid-wrong-secret.enc.json");
    const writerVault = new PersistentGalleryVault(validVaultPath, secret);
    await writerVault.saveEntry({
      galleryId: "33333333-3333-4333-8333-333333333333",
      accessKey: "do-not-decrypt",
      ownerHash: "owner-a",
      sessionId: "session-1",
      destinationId: "dest-1",
      createdAt: "2026-12-17T06:00:00Z",
    });
    const wrongSecretVault = new PersistentGalleryVault(
      validVaultPath,
      "completely-different-vault-secret-32-chars",
    );
    await expect(
      wrongSecretVault.getAuthorizedKey(
        "33333333-3333-4333-8333-333333333333",
        "owner-a",
        "session-1",
      ),
    ).rejects.toMatchObject({ code: "gallery_vault_corrupted", httpStatus: 503 });
    expect(
      await writerVault.getAuthorizedKey(
        "33333333-3333-4333-8333-333333333333",
        "owner-a",
        "session-1",
      ),
    ).toBe("do-not-decrypt");
  });
});

describe("Secret redaction", () => {
  it("scrubs itinerary, gallery, and provider keys from diagnostic text", () => {
    const raw =
      "Upstream error for X-Itinerary-Key=my-itinerary-key and AIzaSyDummyKeyValue12345 with gallery-secret-abc";
    const safe = redactSensitiveText(raw, [
      "my-itinerary-key",
      "gallery-secret-abc",
    ]);
    expect(safe).not.toContain("my-itinerary-key");
    expect(safe).not.toContain("gallery-secret-abc");
    expect(safe).not.toContain("AIzaSyDummyKeyValue12345");
  });
});
