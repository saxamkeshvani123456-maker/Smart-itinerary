import { createHash } from "node:crypto";
import path from "node:path";
import {
  BFF_CRUD_TIMEOUT_MS,
  BFF_DEFAULT_PLAN_TIMEOUT_MS,
  BFF_IMAGE_TIMEOUT_MS,
  isLoopbackOrigin,
} from "./bff-spec";

export const BFF_DEFAULT_BACKEND_URL = "http://127.0.0.1:8000";
export const BFF_DEFAULT_GENERATE_TIMEOUT_MS = 200_000;
export const BFF_DEFAULT_STATUS_TIMEOUT_MS = 5_000;
export const BFF_DEFAULT_HYDRATION_CONCURRENCY = 4;
export const MIN_VAULT_SECRET_LENGTH = 16;

export class BffConfigurationError extends Error {
  readonly code: string;
  readonly httpStatus: number;

  constructor(code: string, message: string, httpStatus = 503) {
    super(message);
    this.name = "BffConfigurationError";
    this.code = code;
    this.httpStatus = httpStatus;
  }
}

export interface ServerConfig {
  backendUrl: string;
  itineraryAccessKey: string | null;
  ownerHash: string;
  galleryVaultSecret: string | null;
  galleryVaultPath: string;
  allowedOrigins: readonly string[];
  planTimeoutMs: number;
  generateTimeoutMs: number;
  imageTimeoutMs: number;
  crudTimeoutMs: number;
  statusTimeoutMs: number;
  hydrationConcurrency: number;
}

function parseIntBounded(
  raw: string | undefined,
  fallback: number,
  min: number,
  max: number,
): number {
  if (!raw) return fallback;
  const parsed = Number.parseInt(raw.trim(), 10);
  if (!Number.isFinite(parsed) || parsed < min || parsed > max) {
    return fallback;
  }
  return parsed;
}

export function deriveOwnerHash(itineraryAccessKey: string | null): string {
  if (!itineraryAccessKey) {
    return "local-anonymous";
  }
  return createHash("sha256").update(itineraryAccessKey, "utf8").digest("hex");
}

function validateBackendUrl(rawUrl: string | undefined): string {
  const candidate = (rawUrl?.trim() || BFF_DEFAULT_BACKEND_URL).replace(/\/+$/, "");
  let parsed: URL;
  try {
    parsed = new URL(candidate);
  } catch {
    throw new BffConfigurationError(
      "bff_invalid_backend_url",
      "The configured backend URL is invalid.",
    );
  }
  if (
    (parsed.protocol !== "http:" && parsed.protocol !== "https:") ||
    !isLoopbackOrigin(parsed.origin) ||
    parsed.username ||
    parsed.password ||
    parsed.pathname !== "/"
  ) {
    throw new BffConfigurationError(
      "bff_unsafe_backend_url",
      "The backend URL must point to a clean loopback origin.",
    );
  }
  return parsed.origin;
}

function parseAllowedOrigins(raw: string | undefined): string[] {
  const defaults = ["http://127.0.0.1:3000", "http://localhost:3000"];
  if (!raw?.trim()) return defaults;
  const origins: string[] = [];
  for (const part of raw.split(",")) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    try {
      const url = new URL(trimmed);
      if (
        (url.protocol === "http:" || url.protocol === "https:") &&
        isLoopbackOrigin(url.origin)
      ) {
        origins.push(url.origin);
      }
    } catch {
      throw new BffConfigurationError(
        "bff_invalid_allowed_origin",
        "Allowed BFF origins must be valid loopback origins.",
      );
    }
  }
  return origins.length > 0 ? origins : defaults;
}

function resolveVaultPath(rawPath: string | undefined): string {
  const configured = rawPath?.trim() || ".data/gallery-vault.enc.json";
  const resolved = path.isAbsolute(configured)
    ? path.normalize(configured)
    : path.resolve(/*turbopackIgnore: true*/ process.cwd(), configured);
  const publicDir = path.resolve(/*turbopackIgnore: true*/ process.cwd(), "public");
  const nextDir = path.resolve(/*turbopackIgnore: true*/ process.cwd(), ".next");
  if (
    resolved.startsWith(publicDir + path.sep) ||
    resolved.startsWith(nextDir + path.sep)
  ) {
    throw new BffConfigurationError(
      "bff_unsafe_vault_path",
      "Gallery credential storage must reside outside public and build directories.",
    );
  }
  return resolved;
}

export function getServerConfig(
  env: Record<string, string | undefined> = process.env,
): ServerConfig {
  const rawKey = env.ITINERARY_ACCESS_KEY?.trim() || null;
  const rawVaultSecret = env.BFF_GALLERY_SECRET?.trim() || null;

  return {
    backendUrl: validateBackendUrl(env.SMART_ITINERARY_BACKEND_URL),
    itineraryAccessKey: rawKey,
    ownerHash: deriveOwnerHash(rawKey),
    galleryVaultSecret: rawVaultSecret,
    galleryVaultPath: resolveVaultPath(env.BFF_GALLERY_VAULT_PATH),
    allowedOrigins: parseAllowedOrigins(env.BFF_ALLOWED_ORIGINS),
    planTimeoutMs: parseIntBounded(
      env.BFF_PLAN_TIMEOUT_MS,
      BFF_DEFAULT_PLAN_TIMEOUT_MS,
      50,
      600_000,
    ),
    generateTimeoutMs: parseIntBounded(
      env.BFF_GENERATE_TIMEOUT_MS,
      BFF_DEFAULT_GENERATE_TIMEOUT_MS,
      50,
      600_000,
    ),
    imageTimeoutMs: parseIntBounded(
      env.BFF_IMAGE_TIMEOUT_MS,
      BFF_IMAGE_TIMEOUT_MS,
      50,
      120_000,
    ),
    crudTimeoutMs: parseIntBounded(
      env.BFF_CRUD_TIMEOUT_MS,
      BFF_CRUD_TIMEOUT_MS,
      50,
      60_000,
    ),
    statusTimeoutMs: parseIntBounded(
      env.BFF_STATUS_TIMEOUT_MS,
      BFF_DEFAULT_STATUS_TIMEOUT_MS,
      50,
      30_000,
    ),
    hydrationConcurrency: parseIntBounded(
      env.BFF_HYDRATION_CONCURRENCY,
      BFF_DEFAULT_HYDRATION_CONCURRENCY,
      1,
      8,
    ),
  };
}

export function requireItineraryAccessKey(config: ServerConfig): string {
  if (!config.itineraryAccessKey) {
    throw new BffConfigurationError(
      "bff_itinerary_key_missing",
      "Trip history access is not configured on the local server.",
      503,
    );
  }
  return config.itineraryAccessKey;
}

export function requireGalleryVaultSecret(config: ServerConfig): string {
  if (!config.galleryVaultSecret || config.galleryVaultSecret.length < MIN_VAULT_SECRET_LENGTH) {
    throw new BffConfigurationError(
      "bff_vault_secret_missing",
      "Local gallery credential storage is not configured securely.",
      503,
    );
  }
  return config.galleryVaultSecret;
}
