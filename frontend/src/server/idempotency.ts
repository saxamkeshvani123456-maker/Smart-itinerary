import { createHash } from "node:crypto";

export const IDEMPOTENCY_TTL_MS = 15 * 60 * 1000;
export const MAX_LOCAL_IDEMPOTENCY_KEYS = 64;

interface KeyRecord {
  fingerprint: string;
  updatedAt: number;
}

export class BffIdempotencyError extends Error {
  readonly code: string;
  readonly httpStatus: number;

  constructor(code: string, message: string, httpStatus: number) {
    super(message);
    this.name = "BffIdempotencyError";
    this.code = code;
    this.httpStatus = httpStatus;
  }
}

function stableStringify(value: unknown): string {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map((item) => stableStringify(item)).join(",")}]`;
  }
  const obj = value as Record<string, unknown>;
  const keys = Object.keys(obj).sort();
  return `{${keys
    .map((k) => `${JSON.stringify(k)}:${stableStringify(obj[k])}`)
    .join(",")}}`;
}

export function fingerprintPlanPayload(payload: unknown): string {
  return createHash("sha256")
    .update(stableStringify(payload), "utf8")
    .digest("hex");
}

export interface BufferedHttpResult {
  status: number;
  bodyText: string;
  requestId: string;
  contentType: string;
}

/**
 * Coordinates single-flight deduplication and input-fingerprint conflict detection
 * per owner + Idempotency-Key in the BFF process.
 */
export class LocalPlanningCoordinator {
  private readonly inFlight = new Map<
    string,
    { fingerprint: string; promise: Promise<BufferedHttpResult> }
  >();
  private readonly seenKeys = new Map<string, KeyRecord>();

  private pruneExpired(now: number): void {
    for (const [key, record] of this.seenKeys.entries()) {
      if (now - record.updatedAt > IDEMPOTENCY_TTL_MS) {
        this.seenKeys.delete(key);
      }
    }
    while (this.seenKeys.size > MAX_LOCAL_IDEMPOTENCY_KEYS) {
      const oldestKey = this.seenKeys.keys().next().value;
      if (oldestKey === undefined) break;
      this.seenKeys.delete(oldestKey);
    }
  }

  async run(
    scopeKey: string,
    fingerprint: string,
    execute: () => Promise<BufferedHttpResult>,
  ): Promise<BufferedHttpResult> {
    const now = Date.now();
    this.pruneExpired(now);

    const active = this.inFlight.get(scopeKey);
    if (active) {
      if (active.fingerprint !== fingerprint) {
        throw new BffIdempotencyError(
          "idempotency_conflict",
          "This planning key is already in progress with different travel requirements.",
          409,
        );
      }
      return active.promise;
    }

    const previous = this.seenKeys.get(scopeKey);
    if (previous && previous.fingerprint !== fingerprint) {
      throw new BffIdempotencyError(
        "idempotency_conflict",
        "This planning key was already used with different travel requirements.",
        409,
      );
    }

    const promise = execute().then(
      (result) => {
        if (result.status < 500 || result.status === 503) {
          this.seenKeys.set(scopeKey, { fingerprint, updatedAt: Date.now() });
        }
        return result;
      },
      (error) => {
        throw error;
      },
    ).finally(() => {
      if (this.inFlight.get(scopeKey)?.promise === promise) {
        this.inFlight.delete(scopeKey);
      }
    });

    this.inFlight.set(scopeKey, { fingerprint, promise });
    return promise;
  }

  clear(): void {
    this.inFlight.clear();
    this.seenKeys.clear();
  }
}

export const sharedPlanningCoordinator = new LocalPlanningCoordinator();
