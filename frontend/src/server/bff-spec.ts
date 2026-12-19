/**
 * Server-only BFF configuration and allowlist specification (Phase F1.3 foundation).
 * No browser component may import this module.
 */

export const BFF_DEFAULT_PLAN_TIMEOUT_MS = 300_000;
export const BFF_IMAGE_TIMEOUT_MS = 30_000;
export const BFF_CRUD_TIMEOUT_MS = 20_000;

export const ALLOWED_UPSTREAM_PATHS = {
  health: "/health",
  status: "/api/v1/status",
  databaseStatus: "/api/v1/status/database",
  validateRequirements: "/api/v1/travel-requirements/validate",
  generateItinerary: "/api/v1/itineraries/generate",
  debugItinerary: "/api/v1/itineraries/debug",
  planItinerary: "/api/v1/itineraries/plan",
  retrieveImages: "/api/v1/itineraries/images",
  savedList: "/api/v1/itineraries/saved",
  manualGalleries: "/api/v1/itineraries/images/manual/galleries",
} as const;

export const STRIPPED_FORWARDING_HEADERS = [
  "forwarded",
  "x-forwarded-for",
  "x-forwarded-host",
  "x-forwarded-proto",
  "host",
  "cookie",
] as const;

export function getBffPlanTimeoutMs(
  env: Record<string, string | undefined> = process.env,
): number {
  const raw = env.BFF_PLAN_TIMEOUT_MS;
  if (!raw) return BFF_DEFAULT_PLAN_TIMEOUT_MS;
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isFinite(parsed) || parsed < 30_000 || parsed > 600_000) {
    return BFF_DEFAULT_PLAN_TIMEOUT_MS;
  }
  return parsed;
}

export function isLoopbackOrigin(originOrHost: string | null | undefined): boolean {
  if (!originOrHost) return false;
  try {
    const url = originOrHost.includes("://")
      ? new URL(originOrHost)
      : new URL(`http://${originOrHost}`);
    return (
      url.hostname === "127.0.0.1" ||
      url.hostname === "localhost" ||
      url.hostname === "::1" ||
      url.hostname === "[::1]"
    );
  } catch {
    return false;
  }
}
