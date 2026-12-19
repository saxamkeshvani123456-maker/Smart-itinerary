import { randomUUID } from "node:crypto";
import type {
  ImageRetrievalResponse,
  PlanRequest,
  SavedPage,
  SavedTrip,
} from "@/lib/api/types";
import {
  AUTOMATIC_IMAGES_PER_SITE,
  toTravelRequirementsInput,
} from "@/lib/api/guards";
import { ALLOWED_UPSTREAM_PATHS } from "./bff-spec";
import {
  getServerConfig,
  requireGalleryVaultSecret,
  requireItineraryAccessKey,
  type ServerConfig,
} from "./config";
import { PersistentGalleryVault } from "./gallery-vault";
import {
  fingerprintPlanPayload,
  LocalPlanningCoordinator,
  sharedPlanningCoordinator,
} from "./idempotency";
import {
  hydrateSavedPage,
  PrivateSavedTripCache,
  sharedSavedTripCache,
} from "./saved-hydration";
import {
  assertAllowedQueryParams,
  assertValidHostAndOrigin,
  assertValidIdempotencyKey,
  assertValidUuid,
  BffSecurityError,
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
} from "./upstream-client";
import {
  rewriteImageRetrievalResponse,
  rewriteSavedTripImages,
} from "./url-rewriter";

export const MAX_JSON_BODY_BYTES = 256 * 1024;
export const MAX_IMAGE_REQUEST_BYTES = 2 * 1024 * 1024;
export const MAX_GALLERY_ASSOCIATION_BYTES = 4096;

export interface BffDeps {
  config?: ServerConfig;
  fetchImpl?: typeof fetch;
  coordinator?: LocalPlanningCoordinator;
  savedCache?: PrivateSavedTripCache;
  vault?: PersistentGalleryVault;
}

function resolveVault(config: ServerConfig, deps?: BffDeps): PersistentGalleryVault {
  if (deps?.vault) return deps.vault;
  const secret = requireGalleryVaultSecret(config);
  return new PersistentGalleryVault(config.galleryVaultPath, secret);
}

export async function handleSimpleGet(
  request: Request,
  upstreamPath: string,
  routeLabel: string,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    const url = new URL(request.url);
    assertAllowedQueryParams(url, new Set());

    const result = await callUpstreamBuffered(config, {
      method: "GET",
      path: upstreamPath,
      timeoutMs: config.statusTimeoutMs,
      requestId,
      routeLabel,
      fetchImpl: deps?.fetchImpl,
    });
    return bufferedResultToResponse(result);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleValidateTravelRequirements(
  request: Request,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const body = await readBoundedJsonBody<Record<string, unknown>>(
      request,
      MAX_JSON_BODY_BYTES,
    );
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      throw new BffSecurityError("invalid_json", "Send a JSON object.", 400);
    }
    const sanitizedBody = toTravelRequirementsInput(body as PlanRequest);

    const result = await callUpstreamBuffered(config, {
      method: "POST",
      path: ALLOWED_UPSTREAM_PATHS.validateRequirements,
      timeoutMs: config.crudTimeoutMs,
      requestId,
      contentType: "application/json",
      body: JSON.stringify(sanitizedBody),
      routeLabel: "/api/bff/travel-requirements/validate",
      fetchImpl: deps?.fetchImpl,
    });
    return bufferedResultToResponse(result);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handlePlanItinerary(
  request: Request,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const itineraryKey = requireItineraryAccessKey(config);

    const body = await readBoundedJsonBody<Record<string, unknown>>(
      request,
      MAX_JSON_BODY_BYTES,
    );
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      throw new BffSecurityError("invalid_json", "Send a JSON object.", 400);
    }
    const automaticPlanBody: Record<string, unknown> = {
      ...body,
      images_per_site: AUTOMATIC_IMAGES_PER_SITE,
    };

    const suppliedKey = assertValidIdempotencyKey(
      request.headers.get("idempotency-key"),
    );
    const idempotencyKey = suppliedKey ?? randomUUID();
    const coordinator = deps?.coordinator ?? sharedPlanningCoordinator;
    const fingerprint = fingerprintPlanPayload(automaticPlanBody);
    const scopeKey = `${config.ownerHash}:${idempotencyKey}`;

    const result = await coordinator.run(scopeKey, fingerprint, () =>
      callUpstreamBuffered(config!, {
        method: "POST",
        path: ALLOWED_UPSTREAM_PATHS.planItinerary,
        timeoutMs: config!.planTimeoutMs,
        requestId,
        itineraryAccessKey: itineraryKey,
        idempotencyKey,
        contentType: "application/json",
        body: JSON.stringify(automaticPlanBody),
        checkSavedHistoryOnTimeout: true,
        routeLabel: "/api/bff/itineraries/plan",
        fetchImpl: deps?.fetchImpl,
      }),
    );

    const response = bufferedResultToResponse(result);
    response.headers.set("Idempotency-Key", idempotencyKey);
    return response;
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleGenerateItinerary(
  request: Request,
  deps?: BffDeps,
  debug = false,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const body = await readBoundedJsonBody<Record<string, unknown>>(
      request,
      MAX_JSON_BODY_BYTES,
    );
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      throw new BffSecurityError("invalid_json", "Send a JSON object.", 400);
    }
    const sanitizedBody = toTravelRequirementsInput(body as PlanRequest);

    const result = await callUpstreamBuffered(config, {
      method: "POST",
      path: debug ? ALLOWED_UPSTREAM_PATHS.debugItinerary : ALLOWED_UPSTREAM_PATHS.generateItinerary,
      timeoutMs: config.generateTimeoutMs,
      requestId,
      itineraryAccessKey: debug ? requireItineraryAccessKey(config) : config.itineraryAccessKey,
      contentType: "application/json",
      body: JSON.stringify(sanitizedBody),
      checkSavedHistoryOnTimeout: !debug,
      routeLabel: debug ? "/api/bff/itineraries/debug" : "/api/bff/itineraries/generate",
      fetchImpl: deps?.fetchImpl,
    });
    return bufferedResultToResponse(result);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleRetrieveImages(
  request: Request,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    const url = new URL(request.url);
    assertAllowedQueryParams(url, new Set(["itinerary_id", "gallery_id"]));

    const rawItineraryId = url.searchParams.get("itinerary_id");
    const rawGalleryId = url.searchParams.get("gallery_id");
    const itineraryId = rawItineraryId
      ? assertValidUuid(rawItineraryId, "itinerary_id")
      : null;
    const galleryId = rawGalleryId
      ? assertValidUuid(rawGalleryId, "gallery_id")
      : null;

    const itineraryKey = itineraryId ? requireItineraryAccessKey(config) : null;
    let galleryKey: string | null = null;
    if (galleryId) {
      const sessionId = readExistingSessionId(request, config);
      if (!sessionId) {
        return bffErrorResponse(
          requestId,
          403,
          "gallery_access_denied",
          "A local session is required to read manual gallery photographs.",
        );
      }
      const vault = resolveVault(config, deps);
      galleryKey = await vault.getAuthorizedKey(
        galleryId,
        config.ownerHash,
        sessionId,
      );
    }

    const body = await readBoundedJsonBody<Record<string, unknown>>(
      request,
      MAX_IMAGE_REQUEST_BYTES,
    );
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      throw new BffSecurityError("invalid_json", "Send a JSON object.", 400);
    }
    const automaticImageBody: Record<string, unknown> = {
      ...body,
      images_per_site: AUTOMATIC_IMAGES_PER_SITE,
    };

    const upstreamParams = new URLSearchParams();
    if (itineraryId) upstreamParams.set("itinerary_id", itineraryId);
    if (galleryId) upstreamParams.set("gallery_id", galleryId);
    const querySuffix = upstreamParams.toString()
      ? `?${upstreamParams.toString()}`
      : "";

    const result = await callUpstreamBuffered(config, {
      method: "POST",
      path: `${ALLOWED_UPSTREAM_PATHS.retrieveImages}${querySuffix}`,
      timeoutMs: config.imageTimeoutMs,
      requestId,
      itineraryAccessKey: itineraryKey,
      galleryAccessKey: galleryKey,
      contentType: "application/json",
      body: JSON.stringify(automaticImageBody),
      routeLabel: "/api/bff/itineraries/images",
      fetchImpl: deps?.fetchImpl,
    });

    if (result.status === 200) {
      try {
        const parsed = JSON.parse(result.bodyText) as ImageRetrievalResponse;
        const rewritten = rewriteImageRetrievalResponse(parsed);
        if (itineraryId) (deps?.savedCache ?? sharedSavedTripCache).invalidate(config.ownerHash, itineraryId);
        return buildJsonResponse(200, rewritten, result.requestId);
      } catch {
        return bufferedResultToResponse(result);
      }
    }
    return bufferedResultToResponse(result);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleListSavedItineraries(
  request: Request,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    const itineraryKey = requireItineraryAccessKey(config);

    const url = new URL(request.url);
    assertAllowedQueryParams(url, new Set(["limit", "offset", "hydrate"]));

    const limitParam = url.searchParams.get("limit") ?? "20";
    const offsetParam = url.searchParams.get("offset") ?? "0";
    const hydrateParam = url.searchParams.get("hydrate") ?? "false";

    const limit = Number.parseInt(limitParam, 10);
    const offset = Number.parseInt(offsetParam, 10);
    if (
      !Number.isInteger(limit) ||
      limit < 1 ||
      limit > 50 ||
      !/^\d+$/.test(limitParam)
    ) {
      throw new BffSecurityError(
        "invalid_pagination",
        "Limit must be an integer between 1 and 50.",
        400,
      );
    }
    if (
      !Number.isInteger(offset) ||
      offset < 0 ||
      offset > 10_000 ||
      !/^\d+$/.test(offsetParam)
    ) {
      throw new BffSecurityError(
        "invalid_pagination",
        "Offset must be an integer between 0 and 10,000.",
        400,
      );
    }
    if (hydrateParam !== "true" && hydrateParam !== "false") {
      throw new BffSecurityError(
        "invalid_query_parameter",
        "Hydrate must be true or false.",
        400,
      );
    }

    const listResult = await callUpstreamBuffered(config, {
      method: "GET",
      path: `${ALLOWED_UPSTREAM_PATHS.savedList}?limit=${limit}&offset=${offset}`,
      timeoutMs: config.crudTimeoutMs,
      requestId,
      itineraryAccessKey: itineraryKey,
      routeLabel: "/api/bff/itineraries/saved",
      fetchImpl: deps?.fetchImpl,
    });

    if (listResult.status !== 200 || hydrateParam !== "true") {
      return bufferedResultToResponse(listResult);
    }

    const page = JSON.parse(listResult.bodyText) as SavedPage;
    const activeConfig = config;
    const hydrated = await hydrateSavedPage({
      page,
      ownerHash: activeConfig.ownerHash,
      concurrency: activeConfig.hydrationConcurrency,
      cache: deps?.savedCache ?? sharedSavedTripCache,
      fetchDetail: async (itineraryId) => {
        const detailResult = await callUpstreamBuffered(activeConfig, {
          method: "GET",
          path: `${ALLOWED_UPSTREAM_PATHS.savedList}/${itineraryId}`,
          timeoutMs: activeConfig.crudTimeoutMs,
          requestId,
          itineraryAccessKey: itineraryKey,
          routeLabel: "/api/bff/itineraries/saved/[itineraryId]",
          fetchImpl: deps?.fetchImpl,
        });
        if (detailResult.status !== 200) return null;
        try {
          const parsed = JSON.parse(detailResult.bodyText) as SavedTrip;
          return rewriteSavedTripImages(parsed);
        } catch {
          return null;
        }
      },
    });

    return buildJsonResponse(200, hydrated, listResult.requestId);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleGetSavedItinerary(
  request: Request,
  rawItineraryId: string,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const itineraryId = assertValidUuid(rawItineraryId, "itinerary_id");
    const itineraryKey = requireItineraryAccessKey(config);

    const result = await callUpstreamBuffered(config, {
      method: "GET",
      path: `${ALLOWED_UPSTREAM_PATHS.savedList}/${itineraryId}`,
      timeoutMs: config.crudTimeoutMs,
      requestId,
      itineraryAccessKey: itineraryKey,
      routeLabel: "/api/bff/itineraries/saved/[itineraryId]",
      fetchImpl: deps?.fetchImpl,
    });

    if (result.status === 200) {
      try {
        const parsed = JSON.parse(result.bodyText) as SavedTrip;
        const rewritten = rewriteSavedTripImages(parsed);
        (deps?.savedCache ?? sharedSavedTripCache).setCached(
          config.ownerHash,
          itineraryId,
          rewritten,
        );
        return buildJsonResponse(200, rewritten, result.requestId);
      } catch {
        return bufferedResultToResponse(result);
      }
    }
    if ([401, 403, 404, 410].includes(result.status))
      (deps?.savedCache ?? sharedSavedTripCache).invalidate(config.ownerHash, itineraryId);
    return bufferedResultToResponse(result);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleDeleteSavedItinerary(
  request: Request,
  rawItineraryId: string,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const itineraryId = assertValidUuid(rawItineraryId, "itinerary_id");
    const itineraryKey = requireItineraryAccessKey(config);

    const result = await callUpstreamBuffered(config, {
      method: "DELETE",
      path: `${ALLOWED_UPSTREAM_PATHS.savedList}/${itineraryId}`,
      timeoutMs: config.crudTimeoutMs,
      requestId,
      itineraryAccessKey: itineraryKey,
      routeLabel: "/api/bff/itineraries/saved/[itineraryId]",
      fetchImpl: deps?.fetchImpl,
    });
    if (result.status === 204) {
      (deps?.savedCache ?? sharedSavedTripCache).invalidate(
        config.ownerHash,
        itineraryId,
      );
    }
    return bufferedResultToResponse(result);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}

export async function handleAssociateSavedGallery(
  request: Request,
  rawItineraryId: string,
  deps?: BffDeps,
): Promise<Response> {
  const requestId = getRequestCorrelationId(request);
  let config: ServerConfig | undefined;
  try {
    config = deps?.config ?? getServerConfig();
    assertValidHostAndOrigin(request, config);
    assertAllowedQueryParams(new URL(request.url), new Set());
    const itineraryId = assertValidUuid(rawItineraryId, "itinerary_id");
    const itineraryKey = requireItineraryAccessKey(config);

    const body = await readBoundedJsonBody<{ gallery_id?: unknown }>(
      request,
      MAX_GALLERY_ASSOCIATION_BYTES,
    );
    if (!body || typeof body !== "object" || Array.isArray(body)) {
      throw new BffSecurityError("invalid_json", "Send a JSON object.", 400);
    }
    const galleryId = assertValidUuid(
      typeof body.gallery_id === "string" ? body.gallery_id : null,
      "gallery_id",
    );

    const sessionId = readExistingSessionId(request, config);
    if (!sessionId) {
      return bffErrorResponse(
        requestId,
        403,
        "gallery_access_denied",
        "A local session is required to associate this manual gallery.",
      );
    }
    const vault = resolveVault(config, deps);
    const galleryKey = await vault.getAuthorizedKey(
      galleryId,
      config.ownerHash,
      sessionId,
    );

    const result = await callUpstreamBuffered(config, {
      method: "POST",
      path: `${ALLOWED_UPSTREAM_PATHS.savedList}/${itineraryId}/galleries`,
      timeoutMs: config.crudTimeoutMs,
      requestId,
      itineraryAccessKey: itineraryKey,
      galleryAccessKey: galleryKey,
      contentType: "application/json",
      body: JSON.stringify({ gallery_id: galleryId }),
      routeLabel: "/api/bff/itineraries/saved/[itineraryId]/galleries",
      fetchImpl: deps?.fetchImpl,
    });
    if (result.status === 204) {
      (deps?.savedCache ?? sharedSavedTripCache).invalidate(
        config.ownerHash,
        itineraryId,
      );
    }
    return bufferedResultToResponse(result);
  } catch (error) {
    return handleBffError(error, requestId, config);
  }
}
