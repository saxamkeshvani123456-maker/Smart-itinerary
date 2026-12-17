import { createHmac, hkdfSync, randomUUID, timingSafeEqual } from "node:crypto";
import { isLoopbackOrigin } from "./bff-spec";
import type { ServerConfig } from "./config";
import { requireGalleryVaultSecret } from "./config";

export const SESSION_COOKIE_NAME = "si_session";
export const CSRF_HEADER_NAME = "x-requested-with";
export const CSRF_HEADER_VALUE = "SmartItinerary";

const UUID_REGEX =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const IDEMPOTENCY_KEY_REGEX = /^[A-Za-z0-9._:-]{1,128}$/;
const ALLOWED_VARIANTS = new Set(["file", "thumbnail"]);

export class BffSecurityError extends Error {
  readonly code: string;
  readonly httpStatus: number;

  constructor(code: string, message: string, httpStatus: number) {
    super(message);
    this.name = "BffSecurityError";
    this.code = code;
    this.httpStatus = httpStatus;
  }
}

export function isValidUuid(value: string | null | undefined): value is string {
  return typeof value === "string" && UUID_REGEX.test(value);
}

export function assertValidUuid(value: string | null | undefined, label: string): string {
  if (!isValidUuid(value)) {
    throw new BffSecurityError(
      "invalid_identifier",
      `The supplied ${label} is invalid.`,
      400,
    );
  }
  return value.toLowerCase();
}

export function assertValidVariant(variant: string | null | undefined): "file" | "thumbnail" {
  if (!variant || !ALLOWED_VARIANTS.has(variant)) {
    throw new BffSecurityError(
      "invalid_image_variant",
      "Choose file or thumbnail for manual image retrieval.",
      400,
    );
  }
  return variant as "file" | "thumbnail";
}

export function assertValidIdempotencyKey(value: string | null): string | null {
  if (value === null) return null;
  if (!IDEMPOTENCY_KEY_REGEX.test(value)) {
    throw new BffSecurityError(
      "invalid_idempotency_key",
      "Idempotency-Key must be 1 to 128 letters, digits, periods, underscores, colons, or hyphens.",
      400,
    );
  }
  return value;
}

export function assertAllowedQueryParams(
  url: URL,
  allowedKeys: ReadonlySet<string>,
): void {
  for (const key of url.searchParams.keys()) {
    if (!allowedKeys.has(key)) {
      throw new BffSecurityError(
        "unexpected_query_parameter",
        "Remove unsupported query parameters from the request.",
        400,
      );
    }
  }
}

export function assertValidHostAndOrigin(
  request: Request,
  config: ServerConfig,
): void {
  const host = request.headers.get("host");
  if (host !== null && !isLoopbackOrigin(host)) {
    throw new BffSecurityError(
      "forbidden_host",
      "Requests are accepted only on local loopback hosts.",
      403,
    );
  }

  const method = request.method.toUpperCase();
  const isMutation =
    method === "POST" ||
    method === "PUT" ||
    method === "PATCH" ||
    method === "DELETE";

  if (!isMutation) {
    return;
  }

  const origin = request.headers.get("origin");
  const referer = request.headers.get("referer");
  const secFetchSite = request.headers.get("sec-fetch-site");

  if (
    secFetchSite &&
    secFetchSite !== "same-origin" &&
    secFetchSite !== "none"
  ) {
    throw new BffSecurityError(
      "forbidden_origin",
      "Cross-site state-changing requests are rejected.",
      403,
    );
  }

  if (origin) {
    if (!config.allowedOrigins.includes(origin) && !isLoopbackOrigin(origin)) {
      throw new BffSecurityError(
        "forbidden_origin",
        "Origin is not in the local allowlist.",
        403,
      );
    }
  } else if (referer) {
    try {
      const refOrigin = new URL(referer).origin;
      if (
        !config.allowedOrigins.includes(refOrigin) &&
        !isLoopbackOrigin(refOrigin)
      ) {
        throw new BffSecurityError(
          "forbidden_origin",
          "Referer origin is not allowed.",
          403,
        );
      }
    } catch (error) {
      if (error instanceof BffSecurityError) throw error;
      throw new BffSecurityError("forbidden_origin", "Invalid referer.", 403);
    }
  } else {
    throw new BffSecurityError(
      "missing_origin",
      "State-changing local requests require an Origin or Referer header.",
      403,
    );
  }

  const csrfHeader = request.headers.get(CSRF_HEADER_NAME);
  if (csrfHeader !== CSRF_HEADER_VALUE) {
    throw new BffSecurityError(
      "csrf_validation_failed",
      "Missing required local request verification header.",
      403,
    );
  }
}

export function parseCookies(cookieHeader: string | null): Record<string, string> {
  const cookies: Record<string, string> = {};
  if (!cookieHeader) return cookies;
  for (const part of cookieHeader.split(";")) {
    const eqIndex = part.indexOf("=");
    if (eqIndex <= 0) continue;
    const key = part.slice(0, eqIndex).trim();
    const val = part.slice(eqIndex + 1).trim();
    if (key) {
      cookies[key] = decodeURIComponent(val);
    }
  }
  return cookies;
}

function deriveSessionHmacKey(secret: string): Buffer {
  const raw = hkdfSync(
    "sha256",
    Buffer.from(secret, "utf8"),
    Buffer.from("smart-itinerary-session-salt-v1", "utf8"),
    Buffer.from("session-hmac-sha256", "utf8"),
    32,
  );
  return Buffer.from(raw);
}

export function signSessionToken(sessionId: string, secret: string): string {
  const mac = createHmac("sha256", deriveSessionHmacKey(secret))
    .update(sessionId, "utf8")
    .digest("base64url");
  return `${sessionId}.${mac}`;
}

export function verifySessionToken(
  token: string | undefined,
  secret: string,
): string | null {
  if (!token) return null;
  const dot = token.indexOf(".");
  if (dot <= 0) return null;
  const sessionId = token.slice(0, dot);
  const sig = token.slice(dot + 1);
  if (!isValidUuid(sessionId) || !sig) return null;

  const expected = signSessionToken(sessionId, secret).slice(sessionId.length + 1);
  const sigBuf = Buffer.from(sig, "utf8");
  const expectedBuf = Buffer.from(expected, "utf8");
  if (sigBuf.length !== expectedBuf.length) return null;
  return timingSafeEqual(sigBuf, expectedBuf) ? sessionId : null;
}

export function readExistingSessionId(
  request: Request,
  config: ServerConfig,
): string | null {
  const secret = requireGalleryVaultSecret(config);
  const cookies = parseCookies(request.headers.get("cookie"));
  return verifySessionToken(cookies[SESSION_COOKIE_NAME], secret);
}

export function getOrCreateSession(
  request: Request,
  config: ServerConfig,
): { sessionId: string; setCookieHeader: string | null } {
  const secret = requireGalleryVaultSecret(config);
  const existing = readExistingSessionId(request, config);
  if (existing) {
    return { sessionId: existing, setCookieHeader: null };
  }
  const sessionId = randomUUID();
  const signed = signSessionToken(sessionId, secret);
  const isHttps = request.url.startsWith("https://");
  const parts = [
    `${SESSION_COOKIE_NAME}=${encodeURIComponent(signed)}`,
    "Path=/",
    "HttpOnly",
    "SameSite=Lax",
  ];
  if (isHttps) {
    parts.push("Secure");
  }
  return { sessionId, setCookieHeader: parts.join("; ") };
}

export async function readBoundedJsonBody<T = unknown>(
  request: Request,
  maxBytes: number,
): Promise<T> {
  const contentLength = request.headers.get("content-length");
  if (contentLength) {
    const declared = Number.parseInt(contentLength, 10);
    if (Number.isFinite(declared) && declared > maxBytes) {
      throw new BffSecurityError(
        "payload_too_large",
        "Request body exceeds the allowed size limit.",
        413,
      );
    }
  }
  const buffer = await request.arrayBuffer();
  if (buffer.byteLength > maxBytes) {
    throw new BffSecurityError(
      "payload_too_large",
      "Request body exceeds the allowed size limit.",
      413,
    );
  }
  const text = new TextDecoder("utf-8", { fatal: false }).decode(buffer);
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new BffSecurityError(
      "invalid_json",
      "Send a valid JSON object.",
      400,
    );
  }
}
