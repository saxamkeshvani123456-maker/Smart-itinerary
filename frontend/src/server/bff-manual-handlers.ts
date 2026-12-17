import { MAX_MANUAL_UPLOAD_BYTES } from "@/lib/api/guards";
import type { GalleryAccess } from "@/lib/api/types";
import { ALLOWED_UPSTREAM_PATHS } from "./bff-spec";
import {
  getServerConfig,
  requireGalleryVaultSecret,
  type ServerConfig,
} from "./config";
import { PersistentGalleryVault } from "./gallery-vault";
import { logBffEvent } from "./logger";
import {
  assertAllowedQueryParams,
  assertValidHostAndOrigin,
  assertValidUuid,
  assertValidVariant,
  BffSecurityError,
  getOrCreateSession,
  readBoundedJsonBody,
  readExistingSessionId,
} from "./security";
import {
  bffErrorResponse,
  bufferedResultToResponse,
  buildJsonResponse,
  callUpstreamBuffered,
  getRequestCorrelationId,
  handleBffError,
  PRIVATE_NO_STORE_HEADERS,
} from "./upstream-client";
import type { BffDeps } from "./bff-core-handlers";
import { MAX_IMAGE_REQUEST_BYTES } from "./bff-core-handlers";
import { sharedSavedTripCache } from "./saved-hydration";

const MULTIPART_OVERHEAD_BYTES = 512 * 1024;
export const MAX_MULTIPART_BODY_BYTES =
  MAX_MANUAL_UPLOAD_BYTES + MULTIPART_OVERHEAD_BYTES;

const ALLOWED_IMAGE_MIME_TYPES = new Set([
  "image/jpeg",
  "image/png",
  "image/webp",
]);

function resolveVault(config: ServerConfig, deps?: BffDeps): PersistentGalleryVault {
  if (deps?.vault) return deps.vault;
  const secret = requireGalleryVaultSecret(config);
  return new PersistentGalleryVault(config.galleryVaultPath, secret);
}

function hasSupportedImageSignature(bytes: Uint8Array): boolean {
  if (bytes.byteLength < 12) return false;
  // JPEG: FF D8 FF
  if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) {
    return true;
  }
  // PNG: 89 50 4E 47 0D 0A 1A 0A
  if (
    bytes[0] === 0x89 &&
    bytes[1] === 0x50 &&
    bytes[2] === 0x4e &&
    bytes[3] === 0x47
  ) {
    return true;
  }
  // WebP: RIFF....WEBP
  if (
    bytes[0] === 0x52 &&
    bytes[1] === 0x49 &&
    bytes[2] === 0x46 &&
    bytes[3] === 0x46 &&
    bytes[8] === 0x57 &&
    bytes[9] === 0x45 &&
    bytes[10] === 0x42 &&
    bytes[11] === 0x50
  ) {
    return true;
  }
  return false;
}

export async function handleCreateManualGallery(
  request: Request,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const vault = resolveVault(config, deps);
    const { sessionId, setCookieHeader } = getOrCreateSession(request, config);

    const body = await readBoundedJsonBody<{
      itinerary?: unknown;
      destination_id?: unknown;
    }>(request, MAX_IMAGE_REQUEST_BYTES);
    if (
      !body ||
      typeof body !== "object" ||
      Array.isArray(body) ||
      typeof body.destination_id !== "string" ||
      !body.destination_id.trim()
    ) {
      throw new BffSecurityError(
        "invalid_gallery_request",
        "Provide a valid itinerary and destination_id.",
        422,
      );
    }

    const result = await callUpstreamBuffered(config, {
      method: "POST",
      path: ALLOWED_UPSTREAM_PATHS.manualGalleries,
      timeoutMs: config.crudTimeoutMs,
      requestId,
      contentType: "application/json",
      body: JSON.stringify(body),
      routeLabel: "/api/bff/manual/galleries",
      fetchImpl: deps?.fetchImpl,
    });

    if (result.status !== 201) {
      return bufferedResultToResponse(result);
    }

    let created: GalleryAccess;
    try {
      created = JSON.parse(result.bodyText) as GalleryAccess;
    } catch {
      return bffErrorResponse(
        result.requestId,
        502,
        "bff_invalid_upstream_response",
        "The backend returned an unreadable gallery response.",
      );
    }

    if (
      typeof created.gallery_id !== "string" ||
      typeof created.access_key !== "string" ||
      !created.access_key
    ) {
      return bffErrorResponse(
        result.requestId,
        502,
        "bff_invalid_upstream_response",
        "The backend response omitted required gallery details.",
      );
    }

    const galleryId = assertValidUuid(created.gallery_id, "gallery_id");
    await vault.saveEntry({
      galleryId,
      accessKey: created.access_key,
      ownerHash: config.ownerHash,
      sessionId,
      destinationId: body.destination_id.trim(),
      createdAt: new Date().toISOString(),
    });

    const extraHeaders = setCookieHeader
      ? { "Set-Cookie": setCookieHeader }
      : undefined;

    return buildJsonResponse(
      201,
      { gallery_id: galleryId },
      result.requestId,
      extraHeaders,
    );
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleUploadManualImage(
  request: Request,
  rawGalleryId: string,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const galleryId = assertValidUuid(rawGalleryId, "gallery_id");

    const sessionId = readExistingSessionId(request, config);
    if (!sessionId) {
      return bffErrorResponse(
        requestId,
        403,
        "gallery_access_denied",
        "A local session is required to upload manual photographs.",
      );
    }
    const vault = resolveVault(config, deps);
    const galleryKey = await vault.getAuthorizedKey(
      galleryId,
      config.ownerHash,
      sessionId,
    );

    const contentType = request.headers.get("content-type") ?? "";
    if (!contentType.toLowerCase().startsWith("multipart/form-data")) {
      return bffErrorResponse(
        requestId,
        415,
        "unsupported_media_type",
        "Use multipart/form-data.",
      );
    }

    const contentLength = request.headers.get("content-length");
    if (contentLength) {
      const declared = Number.parseInt(contentLength, 10);
      if (Number.isFinite(declared) && declared > MAX_MULTIPART_BODY_BYTES) {
        return bffErrorResponse(
          requestId,
          413,
          "payload_too_large",
          "Multipart upload exceeds the 5 MiB photograph limit.",
        );
      }
    }

    const rawBytes = await request.arrayBuffer();
    if (rawBytes.byteLength > MAX_MULTIPART_BODY_BYTES) {
      return bffErrorResponse(
        requestId,
        413,
        "payload_too_large",
        "Multipart upload exceeds the 5 MiB photograph limit.",
      );
    }

    let formData: FormData;
    try {
      const boundedRequest = new Request(request.url, {
        method: "POST",
        headers: { "content-type": contentType },
        body: rawBytes,
      });
      formData = await boundedRequest.formData();
    } catch {
      return bffErrorResponse(
        requestId,
        422,
        "invalid_photograph_upload",
        "Invalid photograph upload.",
      );
    }

    const entries = Array.from(formData.entries());
    if (entries.length !== 1 || entries[0]?.[0] !== "photograph") {
      return bffErrorResponse(
        requestId,
        422,
        "invalid_photograph_upload",
        "Send a single multipart field named photograph.",
      );
    }

    const fieldVal = entries[0]?.[1];
    if (!(fieldVal instanceof File)) {
      return bffErrorResponse(
        requestId,
        422,
        "invalid_photograph_upload",
        "A photograph file is required.",
      );
    }
    if (fieldVal.size <= 0) {
      return bffErrorResponse(
        requestId,
        422,
        "invalid_photograph_upload",
        "The uploaded photograph is empty.",
      );
    }
    if (fieldVal.size > MAX_MANUAL_UPLOAD_BYTES) {
      return bffErrorResponse(
        requestId,
        413,
        "payload_too_large",
        "Photograph exceeds the 5 MiB limit.",
      );
    }
    if (fieldVal.type && !ALLOWED_IMAGE_MIME_TYPES.has(fieldVal.type)) {
      return bffErrorResponse(
        requestId,
        415,
        "unsupported_media_type",
        "Use JPEG, PNG, or WebP images.",
      );
    }

    const fileBuffer = await fieldVal.arrayBuffer();
    if (!hasSupportedImageSignature(new Uint8Array(fileBuffer))) {
      return bffErrorResponse(
        requestId,
        415,
        "unsupported_media_type",
        "Use still JPEG, PNG, or WebP images.",
      );
    }

    const outboundForm = new FormData();
    outboundForm.append(
      "photograph",
      new Blob([fileBuffer], {
        type: fieldVal.type || "application/octet-stream",
      }),
      "photograph",
    );

    const result = await callUpstreamBuffered(config, {
      method: "POST",
      path: `/api/v1/itineraries/images/manual/${galleryId}`,
      timeoutMs: config.crudTimeoutMs,
      requestId,
      galleryAccessKey: galleryKey,
      body: outboundForm,
      routeLabel: "/api/bff/manual/[galleryId]",
      fetchImpl: deps?.fetchImpl,
    });
    if (result.status === 201) (deps?.savedCache ?? sharedSavedTripCache).invalidateOwner(config.ownerHash);
    return bufferedResultToResponse(result);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleGetManualImage(
  request: Request,
  rawGalleryId: string,
  rawImageId: string,
  rawVariant: string,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  const started = performance.now();
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const galleryId = assertValidUuid(rawGalleryId, "gallery_id");
    const imageId = assertValidUuid(rawImageId, "image_id");
    const variant = assertValidVariant(rawVariant);

    const sessionId = readExistingSessionId(request, config);
    if (!sessionId) {
      return bffErrorResponse(
        requestId,
        403,
        "gallery_access_denied",
        "A local session is required to view manual photographs.",
      );
    }
    const vault = resolveVault(config, deps);
    const galleryKey = await vault.getAuthorizedKey(
      galleryId,
      config.ownerHash,
      sessionId,
    );

    const upstreamPath = `/api/v1/itineraries/images/manual/${galleryId}/${imageId}/${variant}`;
    const targetUrl = new URL(upstreamPath, config.backendUrl);
    if (targetUrl.origin !== config.backendUrl) {
      throw new BffSecurityError(
        "unsafe_upstream_origin",
        "Upstream request escaped loopback backend.",
        400,
      );
    }

    const fetchFn = deps?.fetchImpl ?? fetch;
    const headers = new Headers({
      Accept: "image/jpeg",
      "X-Request-ID": requestId,
      "X-Gallery-Key": galleryKey,
    });

    let upstreamRes: globalThis.Response;
    try {
      upstreamRes = await fetchFn(targetUrl.toString(), {
        method: "GET",
        headers,
        signal: AbortSignal.timeout(config.crudTimeoutMs),
        redirect: "manual",
        cache: "no-store",
      });
    } catch {
      return bffErrorResponse(
        requestId,
        503,
        "bff_upstream_unavailable",
        "Could not retrieve the manual photograph from the local backend.",
      );
    }

    const upstreamRequestId =
      upstreamRes.headers.get("x-request-id")?.trim() || requestId;

    logBffEvent({
      event: "bff_manual_image_get",
      request_id: upstreamRequestId,
      method: "GET",
      route: "/api/bff/manual/[galleryId]/[imageId]/[variant]",
      status: upstreamRes.status,
      duration_ms: Math.round(performance.now() - started),
    });

    if (upstreamRes.status !== 200) {
      const errText = await upstreamRes.text().catch(() => "");
      if (errText) {
        try {
          const parsed = JSON.parse(errText) as unknown;
          return buildJsonResponse(upstreamRes.status, parsed, upstreamRequestId);
        } catch {
          // Fall through to safe error response
        }
      }
      return bffErrorResponse(
        upstreamRequestId,
        upstreamRes.status,
        "manual_image_unavailable",
        "The requested manual photograph is unavailable.",
      );
    }

    const contentType = upstreamRes.headers.get("content-type") ?? "";
    if (!contentType.toLowerCase().startsWith("image/jpeg")) {
      return bffErrorResponse(
        upstreamRequestId,
        502,
        "bff_invalid_image_type",
        "Upstream manual photograph returned an unexpected content type.",
      );
    }

    const responseHeaders = new Headers({
      "Content-Type": "image/jpeg",
      "X-Request-ID": upstreamRequestId,
      ...PRIVATE_NO_STORE_HEADERS,
    });
    const contentLength = upstreamRes.headers.get("content-length");
    if (contentLength && /^\d+$/.test(contentLength)) {
      responseHeaders.set("Content-Length", contentLength);
    }

    return new Response(upstreamRes.body, {
      status: 200,
      headers: responseHeaders,
    });
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleDeleteManualImage(
  request: Request,
  rawGalleryId: string,
  rawImageId: string,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const galleryId = assertValidUuid(rawGalleryId, "gallery_id");
    const imageId = assertValidUuid(rawImageId, "image_id");

    const sessionId = readExistingSessionId(request, config);
    if (!sessionId) {
      return bffErrorResponse(
        requestId,
        403,
        "gallery_access_denied",
        "A local session is required to delete manual photographs.",
      );
    }
    const vault = resolveVault(config, deps);
    const galleryKey = await vault.getAuthorizedKey(
      galleryId,
      config.ownerHash,
      sessionId,
    );

    const result = await callUpstreamBuffered(config, {
      method: "DELETE",
      path: `/api/v1/itineraries/images/manual/${galleryId}/${imageId}`,
      timeoutMs: config.crudTimeoutMs,
      requestId,
      galleryAccessKey: galleryKey,
      routeLabel: "/api/bff/manual/[galleryId]/[imageId]",
      fetchImpl: deps?.fetchImpl,
    });
    if (result.status === 204) (deps?.savedCache ?? sharedSavedTripCache).invalidateOwner(config.ownerHash);
    return bufferedResultToResponse(result);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}
