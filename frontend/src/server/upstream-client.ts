import { randomUUID } from "node:crypto";
import { ALLOWED_UPSTREAM_PATHS } from "./bff-spec";
import { BffConfigurationError, type ServerConfig } from "./config";
import { GalleryVaultError } from "./gallery-vault";
import { BffIdempotencyError, type BufferedHttpResult } from "./idempotency";
import { logBffEvent, redactSensitiveText } from "./logger";
import { BffSecurityError } from "./security";

export const PRIVATE_NO_STORE_HEADERS = {
  "Cache-Control": "private, no-store",
  "X-Content-Type-Options": "nosniff",
} as const;

export type AllowedUpstreamBase =
  (typeof ALLOWED_UPSTREAM_PATHS)[keyof typeof ALLOWED_UPSTREAM_PATHS];

export interface UpstreamFetchOptions {
  method: "GET" | "POST" | "DELETE";
  path: string;
  timeoutMs: number;
  requestId: string;
  itineraryAccessKey?: string | null;
  galleryAccessKey?: string | null;
  idempotencyKey?: string | null;
  contentType?: string;
  body?: BodyInit;
  accept?: string;
  checkSavedHistoryOnTimeout?: boolean;
  routeLabel: string;
  fetchImpl?: typeof fetch;
}

export function getRequestCorrelationId(request: Request): string {
  const incoming = request.headers.get("x-request-id")?.trim();
  if (incoming && /^[A-Za-z0-9._-]{1,64}$/.test(incoming)) {
    return incoming;
  }
  return randomUUID().replace(/-/g, "");
}

export function buildJsonResponse(
  status: number,
  body: unknown,
  requestId: string,
  extraHeaders?: Record<string, string>,
): Response {
  const headers = new Headers({
    "Content-Type": "application/json; charset=utf-8",
    "X-Request-ID": requestId,
    ...PRIVATE_NO_STORE_HEADERS,
    ...extraHeaders,
  });
  return new Response(JSON.stringify(body), { status, headers });
}

export function bffErrorResponse(
  requestId: string,
  status: number,
  code: string,
  message: string,
  extraFields?: Record<string, unknown>,
  extraHeaders?: Record<string, string>,
): Response {
  return buildJsonResponse(
    status,
    {
      error: { code, message },
      request_id: requestId,
      ...extraFields,
    },
    requestId,
    extraHeaders,
  );
}

export function sanitizeUpstreamPayload(
  rawText: string,
  secrets: ReadonlyArray<string | null | undefined>,
): string {
  return redactSensitiveText(rawText, secrets);
}

const TIMEOUT_CAUSE_CODES = new Set([
  "UND_ERR_HEADERS_TIMEOUT",
  "UND_ERR_BODY_TIMEOUT",
  "UND_ERR_CONNECT_TIMEOUT",
  "ETIMEDOUT",
]);
const TIMEOUT_CAUSE_NAMES = new Set([
  "TimeoutError",
  "AbortError",
  "HeadersTimeoutError",
  "BodyTimeoutError",
  "ConnectTimeoutError",
]);
const SOCKET_RESET_CAUSE_CODES = new Set([
  "UND_ERR_SOCKET",
  "ECONNRESET",
  "ECONNABORTED",
  "EPIPE",
]);

function extractFetchCauseCode(error: unknown): string | undefined {
  if (!(error instanceof Error)) return undefined;
  const cause = (error as { cause?: unknown }).cause;
  if (cause && typeof cause === "object") {
    const rawCode = (cause as { code?: unknown }).code;
    if (typeof rawCode === "string" && /^[A-Za-z0-9_]{1,64}$/.test(rawCode)) {
      return rawCode;
    }
    const rawName = (cause as { name?: unknown }).name;
    if (typeof rawName === "string" && /^[A-Za-z0-9_]{1,64}$/.test(rawName)) {
      return rawName;
    }
  }
  return /^[A-Za-z0-9_]{1,64}$/.test(error.name) ? error.name : undefined;
}

function isTimeoutFailure(error: unknown): boolean {
  if (
    error instanceof DOMException &&
    (error.name === "TimeoutError" || error.name === "AbortError")
  ) {
    return true;
  }
  if (!(error instanceof Error)) return false;
  if (TIMEOUT_CAUSE_NAMES.has(error.name)) return true;
  const cause = (error as { cause?: unknown }).cause;
  if (cause && typeof cause === "object") {
    const code = (cause as { code?: unknown }).code;
    const name = (cause as { name?: unknown }).name;
    if (typeof code === "string" && TIMEOUT_CAUSE_CODES.has(code)) return true;
    if (typeof name === "string" && TIMEOUT_CAUSE_NAMES.has(name)) return true;
  }
  return false;
}

function isPreResponseSocketReset(error: unknown): boolean {
  const code = extractFetchCauseCode(error);
  return typeof code === "string" && SOCKET_RESET_CAUSE_CODES.has(code);
}

export async function callUpstreamBuffered(
  config: ServerConfig,
  options: UpstreamFetchOptions,
): Promise<BufferedHttpResult> {
  const started = performance.now();
  const fetchFn = options.fetchImpl ?? fetch;

  // Enforce relative path starting with / and no protocol/host injection
  if (!options.path.startsWith("/") || options.path.includes("://")) {
    throw new BffSecurityError(
      "unsafe_upstream_path",
      "Blocked unsafe upstream path.",
      400,
    );
  }

  const targetUrl = new URL(options.path, config.backendUrl);
  if (targetUrl.origin !== config.backendUrl) {
    throw new BffSecurityError(
      "unsafe_upstream_origin",
      "Upstream request escaped the configured loopback backend.",
      400,
    );
  }

  const headers = new Headers();
  headers.set("Accept", options.accept ?? "application/json");
  headers.set("X-Request-ID", options.requestId);
  if (!options.fetchImpl) {
    // Avoid reusing pooled HTTP/1.1 keep-alive sockets closed by Uvicorn after idle gaps.
    headers.set("Connection", "close");
  }
  if (options.contentType) {
    headers.set("Content-Type", options.contentType);
  }
  if (options.itineraryAccessKey) {
    headers.set("X-Itinerary-Key", options.itineraryAccessKey);
  }
  if (options.galleryAccessKey) {
    headers.set("X-Gallery-Key", options.galleryAccessKey);
  }
  if (options.idempotencyKey) {
    headers.set("Idempotency-Key", options.idempotencyKey);
  }

  const secrets = [
    config.itineraryAccessKey,
    config.galleryVaultSecret,
    options.galleryAccessKey,
  ];
  const canRetryReset =
    options.method === "GET" || Boolean(options.idempotencyKey);

  for (let attempt = 0; attempt < 2; attempt += 1) {
    const remainingMs = Math.max(
      1,
      Math.round(options.timeoutMs - (performance.now() - started)),
    );
    const signal = AbortSignal.timeout(remainingMs);
    try {
      const response = await fetchFn(targetUrl.toString(), {
        method: options.method,
        headers,
        body: options.body,
        signal,
        redirect: "manual",
        cache: "no-store",
      });

      const upstreamRequestId =
        response.headers.get("x-request-id")?.trim() || options.requestId;
      const rawText = await response.text();
      const safeText = sanitizeUpstreamPayload(rawText, secrets);
      const contentType =
        response.headers.get("content-type") || "application/json; charset=utf-8";

      let outcome: string | undefined;
      if (safeText && contentType.includes("application/json")) {
        try {
          const parsed = JSON.parse(safeText) as { outcome?: unknown };
          if (typeof parsed.outcome === "string") {
            outcome = parsed.outcome;
          }
        } catch {
          // Non-JSON or partial text handled downstream
        }
      }

      logBffEvent({
        event: "bff_upstream_call",
        request_id: upstreamRequestId,
        method: options.method,
        route: options.routeLabel,
        status: response.status,
        duration_ms: Math.round(performance.now() - started),
        outcome,
      });

      return {
        status: response.status,
        bodyText: safeText,
        requestId: upstreamRequestId,
        contentType,
      };
    } catch (error) {
      const elapsed = Math.round(performance.now() - started);
      if (
        attempt === 0 &&
        canRetryReset &&
        isPreResponseSocketReset(error) &&
        options.timeoutMs - elapsed > 50
      ) {
        continue;
      }

      const reason = extractFetchCauseCode(error);
      if (isTimeoutFailure(error)) {
        logBffEvent({
          event: "bff_upstream_timeout",
          request_id: options.requestId,
          method: options.method,
          route: options.routeLabel,
          status: 504,
          duration_ms: elapsed,
          code: "bff_upstream_timeout",
          reason,
        });
        return {
          status: 504,
          bodyText: JSON.stringify({
            error: {
              code: "bff_upstream_timeout",
              message: options.checkSavedHistoryOnTimeout
                ? "The planning deadline elapsed before a response arrived. Check My Trips before retrying, as your draft may already have been saved."
                : "The backend service did not respond within the configured deadline.",
            },
            request_id: options.requestId,
            ...(options.checkSavedHistoryOnTimeout
              ? { check_saved_history: true }
              : {}),
          }),
          requestId: options.requestId,
          contentType: "application/json; charset=utf-8",
        };
      }

      logBffEvent({
        event: "bff_upstream_unreachable",
        request_id: options.requestId,
        method: options.method,
        route: options.routeLabel,
        status: 503,
        duration_ms: elapsed,
        code: "bff_upstream_unavailable",
        reason,
      });

      return {
        status: 503,
        bodyText: JSON.stringify({
          error: {
            code: "bff_upstream_unavailable",
            message:
              "The local Smart Itinerary backend could not be reached. Verify that FastAPI is running on loopback.",
          },
          request_id: options.requestId,
        }),
        requestId: options.requestId,
        contentType: "application/json; charset=utf-8",
      };
    }
  }

  return {
    status: 503,
    bodyText: JSON.stringify({
      error: {
        code: "bff_upstream_unavailable",
        message:
          "The local Smart Itinerary backend could not be reached. Verify that FastAPI is running on loopback.",
      },
      request_id: options.requestId,
    }),
    requestId: options.requestId,
    contentType: "application/json; charset=utf-8",
  };
}

export function bufferedResultToResponse(result: BufferedHttpResult): Response {
  const headers = new Headers({
    "X-Request-ID": result.requestId,
    ...PRIVATE_NO_STORE_HEADERS,
  });
  if (result.status !== 204) {
    headers.set("Content-Type", result.contentType);
  }
  return new Response(result.status === 204 ? null : result.bodyText, {
    status: result.status,
    headers,
  });
}

export function handleBffError(
  error: unknown,
  requestId: string,
  config?: ServerConfig,
): Response {
  const secrets = config
    ? [config.itineraryAccessKey, config.galleryVaultSecret]
    : [];

  if (
    error instanceof BffConfigurationError ||
    error instanceof BffSecurityError ||
    error instanceof GalleryVaultError ||
    error instanceof BffIdempotencyError
  ) {
    return bffErrorResponse(
      requestId,
      error.httpStatus,
      error.code,
      redactSensitiveText(error.message, secrets),
    );
  }

  return bffErrorResponse(
    requestId,
    500,
    "bff_internal_error",
    "An unexpected local proxy error occurred.",
  );
}
