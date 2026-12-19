import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import {
  mockImageRetrievalResponse,
} from "@/lib/fixtures/images";
import {
  mockPlanDraftPartialImages,
  mockPlanPersistenceFailed,
} from "@/lib/fixtures/plan-outcomes";
import { mockSavedPage, mockSavedTrip } from "@/lib/fixtures/saved-trips";
import { mockValidationSuccess } from "@/lib/fixtures/travel-validation";
import {
  handleAssociateSavedGallery,
  handleDeleteSavedItinerary,
  handleGenerateItinerary,
  handleGetSavedItinerary,
  handleListSavedItineraries,
  handlePlanItinerary,
  handleRetrieveImages,
  handleSimpleGet,
  handleValidateTravelRequirements,
  type BffDeps,
} from "@/server/bff-core-handlers";
import {
  handleCreateManualGallery,
  handleDeleteManualImage,
  handleGetManualImage,
  handleUploadManualImage,
} from "@/server/bff-manual-handlers";
import { ALLOWED_UPSTREAM_PATHS } from "@/server/bff-spec";
import { getServerConfig, type ServerConfig } from "@/server/config";
import { PersistentGalleryVault } from "@/server/gallery-vault";
import { LocalPlanningCoordinator } from "@/server/idempotency";
import { PrivateSavedTripCache } from "@/server/saved-hydration";
import { CSRF_HEADER_NAME, CSRF_HEADER_VALUE } from "@/server/security";

const tempDirs: string[] = [];

async function createTestDeps(
  fetchImpl: typeof fetch,
  overrides: Record<string, string> = {},
): Promise<{ deps: BffDeps; config: ServerConfig; vault: PersistentGalleryVault }> {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), "si-bff-test-"));
  tempDirs.push(dir);
  const vaultPath = path.join(dir, "vault.enc.json");
  const config = getServerConfig({
    SMART_ITINERARY_BACKEND_URL: "http://127.0.0.1:8000",
    ITINERARY_ACCESS_KEY: "test-itinerary-secret-999",
    BFF_GALLERY_SECRET: "test-gallery-vault-secret-32-chars!!",
    BFF_GALLERY_VAULT_PATH: vaultPath,
    ...overrides,
  });
  const vault = new PersistentGalleryVault(
    config.galleryVaultPath,
    config.galleryVaultSecret!,
  );
  return {
    config,
    vault,
    deps: {
      config,
      fetchImpl,
      vault,
      coordinator: new LocalPlanningCoordinator(),
      savedCache: new PrivateSavedTripCache(),
    },
  };
}

function makeMutationHeaders(extra: Record<string, string> = {}): HeadersInit {
  return {
    host: "127.0.0.1:3000",
    origin: "http://127.0.0.1:3000",
    [CSRF_HEADER_NAME]: CSRF_HEADER_VALUE,
    "content-type": "application/json",
    ...extra,
  };
}

afterEach(async () => {
  while (tempDirs.length > 0) {
    const dir = tempDirs.pop();
    if (dir) {
      await fs.rm(dir, { recursive: true, force: true }).catch(() => undefined);
    }
  }
});

describe("System, validation, and planning BFF endpoints", () => {
  it("forwards debug generation once without an idempotency key and keeps the response private", async () => {
    let calls = 0;
    const fetchMock: typeof fetch = async (input, init) => {
      calls++;
      expect(String(input)).toBe("http://127.0.0.1:8000/api/v1/itineraries/debug");
      const headers = new Headers(init?.headers);
      expect(headers.get("X-Itinerary-Key")).toBe("test-itinerary-secret-999");
      expect(headers.get("Idempotency-Key")).toBeNull();
      expect(JSON.parse(String(init?.body))).toEqual({ starting_location: "Tokyo", destinations: ["Almaty"], traveller_count: 1 });
      return new Response(JSON.stringify({ debug_only: true, raw_response: "overlapping times", request_id: "debug-ref" }), { status: 200, headers: { "content-type": "application/json" } });
    };
    const { deps } = await createTestDeps(fetchMock);
    const response = await handleGenerateItinerary(new Request("http://127.0.0.1:3000/api/bff/itineraries/debug", {
      method: "POST", headers: makeMutationHeaders(), body: JSON.stringify({ starting_location: "Tokyo", destinations: ["Almaty"], traveller_count: 1, images_per_site: 8 }),
    }), deps, true);
    expect(response.status).toBe(200);
    expect(response.headers.get("cache-control")).toContain("no-store");
    expect(await response.json()).toMatchObject({ debug_only: true, raw_response: "overlapping times" });
    expect(calls).toBe(1);
  });

  it("forwards health, status, database, and travel validation cleanly", async () => {
    const seenUrls: string[] = [];
    const fetchMock: typeof fetch = async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      seenUrls.push(url);
      if (url.endsWith("/health")) {
        return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
      }
      if (url.endsWith("/api/v1/status")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            name: "Smart Itinerary API",
            version: "0.1.0",
            environment: "development",
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/v1/status/database")) {
        return new Response(JSON.stringify({ status: "connected" }), { status: 200 });
      }
      return new Response(JSON.stringify(mockValidationSuccess), {
        status: 200,
        headers: { "x-request-id": "req-val-1" },
      });
    };

    const { deps } = await createTestDeps(fetchMock);

    const h = await handleSimpleGet(
      new Request("http://127.0.0.1:3000/api/bff/health", {
        headers: { host: "127.0.0.1:3000" },
      }),
      ALLOWED_UPSTREAM_PATHS.health,
      "/api/bff/health",
      deps,
    );
    expect(h.status).toBe(200);

    const s = await handleSimpleGet(
      new Request("http://127.0.0.1:3000/api/bff/status", {
        headers: { host: "127.0.0.1:3000" },
      }),
      ALLOWED_UPSTREAM_PATHS.status,
      "/api/bff/status",
      deps,
    );
    expect(s.status).toBe(200);

    const db = await handleSimpleGet(
      new Request("http://127.0.0.1:3000/api/bff/status/database", {
        headers: { host: "127.0.0.1:3000" },
      }),
      ALLOWED_UPSTREAM_PATHS.databaseStatus,
      "/api/bff/status/database",
      deps,
    );
    expect(db.status).toBe(200);

    const valRes = await handleValidateTravelRequirements(
      new Request("http://127.0.0.1:3000/api/bff/travel-requirements/validate", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          starting_location: "Kyoto, Japan",
          destinations: ["Fushimi Inari Taisha"],
          traveller_count: 2,
        }),
      }),
      deps,
    );
    expect(valRes.status).toBe(200);
    expect(valRes.headers.get("x-request-id")).toBe("req-val-1");
    expect(seenUrls).toHaveLength(4);
  });

  it("strips spoofed forwarding/auth headers and injects server X-Itinerary-Key on /plan and /generate", async () => {
    let capturedHeaders: Headers | null = null;
    const fetchMock: typeof fetch = async (_input, init) => {
      capturedHeaders = new Headers(init?.headers);
      return new Response(JSON.stringify(mockPlanDraftPartialImages), {
        status: 200,
        headers: {
          "content-type": "application/json",
          "x-request-id": "req-plan-ok",
        },
      });
    };

    const { deps } = await createTestDeps(fetchMock);
    const req = new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
      method: "POST",
      headers: makeMutationHeaders({
        "x-itinerary-key": "spoofed-browser-key",
        "x-gallery-key": "spoofed-gallery-key",
        forwarded: "for=1.2.3.4",
        "x-forwarded-for": "1.2.3.4",
        "idempotency-key": "idem-key-1",
      }),
      body: JSON.stringify({
        starting_location: "Tokyo Station, Tokyo",
        destinations: ["Kyoto, Japan"],
        traveller_count: 2,
      }),
    });

    const res = await handlePlanItinerary(req, deps);
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("private, no-store");
    expect(res.headers.get("idempotency-key")).toBe("idem-key-1");

    expect(capturedHeaders!.get("x-itinerary-key")).toBe("test-itinerary-secret-999");
    expect(capturedHeaders!.get("x-gallery-key")).toBeNull();
    expect(capturedHeaders!.get("forwarded")).toBeNull();
    expect(capturedHeaders!.get("x-forwarded-for")).toBeNull();
    expect(capturedHeaders!.get("idempotency-key")).toBe("idem-key-1");

    const genRes = await handleGenerateItinerary(
      new Request("http://127.0.0.1:3000/api/bff/itineraries/generate", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          starting_location: "Kyoto",
          destinations: ["Nara"],
          traveller_count: 1,
        }),
      }),
      deps,
    );
    expect(genRes.status).toBe(200);
  });

  it("preserves HTTP 503 persistence_failed usable draft and rejects idempotency conflicts", async () => {
    const fetchMock: typeof fetch = async () =>
      new Response(JSON.stringify(mockPlanPersistenceFailed), {
        status: 503,
        headers: {
          "content-type": "application/json",
          "x-request-id": "req-503-draft",
        },
      });

    const { deps } = await createTestDeps(fetchMock);
    const payloadA = {
      starting_location: "Tokyo",
      destinations: ["Kyoto"],
      traveller_count: 2,
    };
    const res = await handlePlanItinerary(
      new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
        method: "POST",
        headers: makeMutationHeaders({ "idempotency-key": "same-key-123" }),
        body: JSON.stringify(payloadA),
      }),
      deps,
    );
    expect(res.status).toBe(503);
    const body = (await res.json()) as typeof mockPlanPersistenceFailed;
    expect(body.outcome).toBe("persistence_failed");
    expect(body.itinerary.trip_title).toBe(mockPlanPersistenceFailed.itinerary.trip_title);

    // Same key with changed input returns 409 idempotency_conflict without calling upstream
    const conflictRes = await handlePlanItinerary(
      new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
        method: "POST",
        headers: makeMutationHeaders({ "idempotency-key": "same-key-123" }),
        body: JSON.stringify({ ...payloadA, traveller_count: 4 }),
      }),
      deps,
    );
    expect(conflictRes.status).toBe(409);
    const errBody = (await conflictRes.json()) as { error: { code: string } };
    expect(errBody.error.code).toBe("idempotency_conflict");
  });

  it("handles shortened planning deadline timeouts safely with check_saved_history hint", async () => {
    const fetchMock: typeof fetch = (_input, init) =>
      new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new DOMException("Timed out", "TimeoutError"));
        });
      });

    const { deps } = await createTestDeps(fetchMock, {
      BFF_PLAN_TIMEOUT_MS: "60",
    });

    const res = await handlePlanItinerary(
      new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          starting_location: "Jaipur",
          destinations: ["Amer Fort"],
          traveller_count: 2,
        }),
      }),
      deps,
    );
    expect(res.status).toBe(504);
    const body = (await res.json()) as {
      error: { code: string };
      check_saved_history: boolean;
    };
    expect(body.error.code).toBe("bff_upstream_timeout");
    expect(body.check_saved_history).toBe(true);
  });

  it("retries pre-response keep-alive socket resets on idempotent planning and classifies Undici header timeouts as 504", async () => {
    let calls = 0;
    const resetFetch: typeof fetch = async () => {
      calls += 1;
      if (calls === 1) {
        const err = new TypeError("fetch failed") as TypeError & { cause?: unknown };
        err.cause = Object.assign(new Error("other side closed"), {
          code: "UND_ERR_SOCKET",
        });
        throw err;
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "content-type": "application/json", "x-request-id": "req-retry-ok" },
      });
    };

    const { deps: retryDeps } = await createTestDeps(resetFetch);
    const okRes = await handlePlanItinerary(
      new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          starting_location: "Mumbai",
          destinations: ["Stockholm"],
          traveller_count: 1,
        }),
      }),
      retryDeps,
    );
    expect(okRes.status).toBe(200);
    expect(calls).toBe(2);

    const headersTimeoutFetch: typeof fetch = async () => {
      const err = new TypeError("fetch failed") as TypeError & { cause?: unknown };
      err.cause = Object.assign(new Error("Headers Timeout Error"), {
        name: "HeadersTimeoutError",
        code: "UND_ERR_HEADERS_TIMEOUT",
      });
      throw err;
    };
    const { deps: timeoutDeps } = await createTestDeps(headersTimeoutFetch);
    const timeoutRes = await handlePlanItinerary(
      new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          starting_location: "Mumbai",
          destinations: ["Stockholm"],
          traveller_count: 1,
        }),
      }),
      timeoutDeps,
    );
    expect(timeoutRes.status).toBe(504);
    const timeoutBody = (await timeoutRes.json()) as {
      error: { code: string };
      check_saved_history: boolean;
    };
    expect(timeoutBody.error.code).toBe("bff_upstream_timeout");
    expect(timeoutBody.check_saved_history).toBe(true);
  });

  it("rejects oversized JSON request bodies cleanly", async () => {
    const { deps } = await createTestDeps(async () => new Response("{}"));
    const huge = "x".repeat(260 * 1024);
    const res = await handleValidateTravelRequirements(
      new Request("http://127.0.0.1:3000/api/bff/travel-requirements/validate", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({ huge }),
      }),
      deps,
    );
    expect(res.status).toBe(413);
  });

  it("enforces internal images_per_site = 8 on /plan and /images while stripping it from /validate and /generate", async () => {
    const capturedBodies: Array<{ url: string; body: Record<string, unknown> }> = [];
    const fetchMock: typeof fetch = async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const parsed = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
      capturedBodies.push({ url, body: parsed });

      if (url.endsWith("/api/v1/travel-requirements/validate")) {
        return new Response(JSON.stringify(mockValidationSuccess), { status: 200 });
      }
      if (url.endsWith("/api/v1/itineraries/images")) {
        return new Response(JSON.stringify(mockImageRetrievalResponse), { status: 200 });
      }
      return new Response(JSON.stringify(mockPlanDraftPartialImages), { status: 200 });
    };

    const { deps } = await createTestDeps(fetchMock);

    await handleValidateTravelRequirements(
      new Request("http://127.0.0.1:3000/api/bff/travel-requirements/validate", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          starting_location: "Jaipur",
          destinations: ["Amer Fort"],
          traveller_count: 2,
          images_per_site: 3,
        }),
      }),
      deps,
    );

    await handleGenerateItinerary(
      new Request("http://127.0.0.1:3000/api/bff/itineraries/generate", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          starting_location: "Jaipur",
          destinations: ["Amer Fort"],
          traveller_count: 2,
          images_per_site: 2,
        }),
      }),
      deps,
    );

    await handlePlanItinerary(
      new Request("http://127.0.0.1:3000/api/bff/itineraries/plan", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          starting_location: "Jaipur",
          destinations: ["Amer Fort"],
          traveller_count: 2,
          images_per_site: 2,
        }),
      }),
      deps,
    );

    await handleRetrieveImages(
      new Request("http://127.0.0.1:3000/api/bff/itineraries/images", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          itinerary: mockPlanDraftPartialImages.itinerary,
          images_per_site: 1,
        }),
      }),
      deps,
    );

    const valCall = capturedBodies.find((c) => c.url.endsWith("/validate"));
    const genCall = capturedBodies.find((c) => c.url.endsWith("/generate"));
    const planCall = capturedBodies.find((c) => c.url.endsWith("/plan"));
    const imgCall = capturedBodies.find((c) => c.url.endsWith("/images"));

    expect("images_per_site" in valCall!.body).toBe(false);
    expect("images_per_site" in genCall!.body).toBe(false);
    expect(planCall!.body.images_per_site).toBe(8);
    expect(imgCall!.body.images_per_site).toBe(8);
  });
});

describe("Manual galleries, protected JPEG delivery, image rewriting, and saved hydration", () => {
  const galleryId = "9c6c1e24-2c1b-4c8d-9b30-2a4a81a30099";
  const imageId = "44444444-4444-4444-8444-444444444444";
  const itineraryId = mockSavedTrip.itinerary_id;

  it("keeps gallery access_key server-side, uploads bounded photos, streams JPEG, associates, and deletes", async () => {
    const upstreamSeenHeaders: Record<string, string | null>[] = [];
    const fetchMock: typeof fetch = async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const headers = new Headers(init?.headers);
      upstreamSeenHeaders.push({
        url,
        galleryKey: headers.get("x-gallery-key"),
        itineraryKey: headers.get("x-itinerary-key"),
      });

      if (url.endsWith("/api/v1/itineraries/images/manual/galleries")) {
        return new Response(
          JSON.stringify({
            gallery_id: galleryId,
            access_key: "top-secret-gallery-key-do-not-leak",
          }),
          { status: 201 },
        );
      }
      if (url.endsWith(`/api/v1/itineraries/images/manual/${galleryId}`)) {
        return new Response(JSON.stringify({ image_id: imageId }), {
          status: 201,
        });
      }
      if (url.endsWith(`/api/v1/itineraries/images/manual/${galleryId}/${imageId}/thumbnail`)) {
        return new Response(new Uint8Array([0xff, 0xd8, 0xff, 0xe0]), {
          status: 200,
          headers: { "content-type": "image/jpeg" },
        });
      }
      if (url.includes("/api/v1/itineraries/images?")) {
        return new Response(
          JSON.stringify({
            images: [
              {
                ...mockImageRetrievalResponse.images[0]!,
                manual_gallery: [
                  {
                    source: "manual",
                    image_title: `Uploaded photograph ${imageId}`,
                    image_url: `http://127.0.0.1:8000/api/v1/itineraries/images/manual/${galleryId}/${imageId}/file`,
                    thumbnail_url: `http://127.0.0.1:8000/api/v1/itineraries/images/manual/${galleryId}/${imageId}/thumbnail`,
                    width: 480,
                    height: 320,
                  },
                ],
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith(`/api/v1/itineraries/saved/${itineraryId}/galleries`)) {
        return new Response(null, { status: 204 });
      }
      if (url.endsWith(`/api/v1/itineraries/images/manual/${galleryId}/${imageId}`)) {
        return new Response(null, { status: 204 });
      }
      return new Response("Not found", { status: 404 });
    };

    const { deps } = await createTestDeps(fetchMock);

    // 1. Create gallery -> access_key must NEVER appear in response JSON
    const createRes = await handleCreateManualGallery(
      new Request("http://127.0.0.1:3000/api/bff/manual/galleries", {
        method: "POST",
        headers: makeMutationHeaders(),
        body: JSON.stringify({
          itinerary: mockSavedTrip.draft.itinerary,
          destination_id: "dest-1",
        }),
      }),
      deps,
    );
    expect(createRes.status).toBe(201);
    const createText = await createRes.text();
    expect(createText).not.toContain("top-secret-gallery-key-do-not-leak");
    expect(JSON.parse(createText)).toEqual({ gallery_id: galleryId });

    const sessionCookie = createRes.headers.get("set-cookie")!.split(";")[0]!;

    // 2. Reject invalid file type before upstream
    const badForm = new FormData();
    badForm.append(
      "photograph",
      new File([new TextEncoder().encode("not an image")], "bad.txt", {
        type: "text/plain",
      }),
    );
    const badUpload = await handleUploadManualImage(
      new Request(`http://127.0.0.1:3000/api/bff/manual/${galleryId}`, {
        method: "POST",
        headers: {
          host: "127.0.0.1:3000",
          origin: "http://127.0.0.1:3000",
          [CSRF_HEADER_NAME]: CSRF_HEADER_VALUE,
          cookie: sessionCookie,
        },
        body: badForm,
      }),
      galleryId,
      deps,
    );
    expect(badUpload.status).toBe(415);

    // 3. Valid JPEG upload
    const jpegBytes = new Uint8Array([
      0xff, 0xd8, 0xff, 0xe0, 0, 16, 0x4a, 0x46, 0x49, 0x46, 0, 1, 1, 0, 0, 1,
    ]);
    const goodForm = new FormData();
    goodForm.append(
      "photograph",
      new File([jpegBytes], "photo.jpg", { type: "image/jpeg" }),
    );
    const uploadRes = await handleUploadManualImage(
      new Request(`http://127.0.0.1:3000/api/bff/manual/${galleryId}`, {
        method: "POST",
        headers: {
          host: "127.0.0.1:3000",
          origin: "http://127.0.0.1:3000",
          [CSRF_HEADER_NAME]: CSRF_HEADER_VALUE,
          cookie: sessionCookie,
        },
        body: goodForm,
      }),
      galleryId,
      deps,
    );
    expect(uploadRes.status).toBe(201);

    // 4. Stream protected thumbnail bytes
    const imgRes = await handleGetManualImage(
      new Request(
        `http://127.0.0.1:3000/api/bff/manual/${galleryId}/${imageId}/thumbnail`,
        {
          headers: { host: "127.0.0.1:3000", cookie: sessionCookie },
        },
      ),
      galleryId,
      imageId,
      "thumbnail",
      deps,
    );
    expect(imgRes.status).toBe(200);
    expect(imgRes.headers.get("content-type")).toBe("image/jpeg");
    expect(imgRes.headers.get("cache-control")).toBe("private, no-store");
    expect(imgRes.headers.get("x-content-type-options")).toBe("nosniff");

    // 5. Retrieve combined images -> rewrites manual URLs to /api/bff/manual/...
    const combinedRes = await handleRetrieveImages(
      new Request(
        `http://127.0.0.1:3000/api/bff/itineraries/images?itinerary_id=${itineraryId}&gallery_id=${galleryId}`,
        {
          method: "POST",
          headers: makeMutationHeaders({ cookie: sessionCookie }),
          body: JSON.stringify({ itinerary: mockSavedTrip.draft.itinerary }),
        },
      ),
      deps,
    );
    expect(combinedRes.status).toBe(200);
    const combinedJson = (await combinedRes.json()) as {
      images: Array<{
        image_url: string;
        attribution: string;
        manual_gallery: Array<{ image_url: string; thumbnail_url: string }>;
      }>;
    };
    expect(combinedJson.images[0]!.attribution).toBe(
      "Wikimedia Contributor. Wikimedia Commons",
    );
    expect(combinedJson.images[0]!.manual_gallery[0]!.thumbnail_url).toBe(
      `/api/bff/manual/${galleryId}/${imageId}/thumbnail`,
    );

    // 6. Associate gallery -> injects both X-Itinerary-Key and X-Gallery-Key
    const assocRes = await handleAssociateSavedGallery(
      new Request(
        `http://127.0.0.1:3000/api/bff/itineraries/saved/${itineraryId}/galleries`,
        {
          method: "POST",
          headers: makeMutationHeaders({ cookie: sessionCookie }),
          body: JSON.stringify({ gallery_id: galleryId }),
        },
      ),
      itineraryId,
      deps,
    );
    expect(assocRes.status).toBe(204);
    const assocCall = upstreamSeenHeaders.find((c) =>
      c.url?.endsWith(`/api/v1/itineraries/saved/${itineraryId}/galleries`),
    );
    expect(assocCall?.itineraryKey).toBe("test-itinerary-secret-999");
    expect(assocCall?.galleryKey).toBe("top-secret-gallery-key-do-not-leak");

    // 7. Delete manual image
    const delRes = await handleDeleteManualImage(
      new Request(
        `http://127.0.0.1:3000/api/bff/manual/${galleryId}/${imageId}`,
        {
          method: "DELETE",
          headers: makeMutationHeaders({ cookie: sessionCookie }),
        },
      ),
      galleryId,
      imageId,
      deps,
    );
    expect(delRes.status).toBe(204);
  });

  it("hydrates saved trips with bounded concurrency and falls back gracefully on detail failure", async () => {
    let activeCalls = 0;
    let maxActiveCalls = 0;
    let detailCallCount = 0;

    const fetchMock: typeof fetch = async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/v1/itineraries/saved?")) {
        return new Response(JSON.stringify(mockSavedPage), { status: 200 });
      }
      if (
        init?.method === "DELETE" &&
        url.endsWith(`/api/v1/itineraries/saved/${mockSavedTrip.itinerary_id}`)
      ) {
        return new Response(null, { status: 204 });
      }
      if (url.endsWith(`/api/v1/itineraries/saved/${mockSavedPage.items[0]!.itinerary_id}`)) {
        detailCallCount++;
        activeCalls++;
        maxActiveCalls = Math.max(maxActiveCalls, activeCalls);
        await new Promise((r) => setTimeout(r, 15));
        activeCalls--;
        return new Response(JSON.stringify(mockSavedTrip), { status: 200 });
      }
      if (url.endsWith(`/api/v1/itineraries/saved/${mockSavedPage.items[1]!.itinerary_id}`)) {
        detailCallCount++;
        return new Response("Unavailable", { status: 503 });
      }
      return new Response("Not found", { status: 404 });
    };

    const { deps } = await createTestDeps(fetchMock);
    const listRes = await handleListSavedItineraries(
      new Request(
        "http://127.0.0.1:3000/api/bff/itineraries/saved?limit=20&offset=0&hydrate=true",
        { headers: { host: "127.0.0.1:3000" } },
      ),
      deps,
    );
    expect(listRes.status).toBe(200);
    const data = (await listRes.json()) as {
      items: Array<{
        hydrationStatus: string;
        durationDays: number | null;
        coverImage: { imageUrl: string } | null;
      }>;
    };
    expect(data.items).toHaveLength(2);
    expect(data.items[0]!.hydrationStatus).toBe("hydrated");
    expect(data.items[0]!.durationDays).toBe(2);
    expect(data.items[0]!.coverImage?.imageUrl).toContain("wikimedia.org");
    expect(data.items[1]!.hydrationStatus).toBe("fallback");
    expect(maxActiveCalls).toBeLessThanOrEqual(4);

    // Second hydrated read uses private owner-scoped cache for card 0
    await handleListSavedItineraries(
      new Request(
        "http://127.0.0.1:3000/api/bff/itineraries/saved?limit=20&offset=0&hydrate=true",
        { headers: { host: "127.0.0.1:3000" } },
      ),
      deps,
    );
    // Card 0 cached; only card 1 retried
    expect(detailCallCount).toBe(3);

    // Get single saved trip & delete saved trip
    const getOne = await handleGetSavedItinerary(
      new Request(
        `http://127.0.0.1:3000/api/bff/itineraries/saved/${mockSavedTrip.itinerary_id}`,
        { headers: { host: "127.0.0.1:3000" } },
      ),
      mockSavedTrip.itinerary_id,
      deps,
    );
    expect(getOne.status).toBe(200);

    const delOne = await handleDeleteSavedItinerary(
      new Request(
        `http://127.0.0.1:3000/api/bff/itineraries/saved/${mockSavedTrip.itinerary_id}`,
        { method: "DELETE", headers: makeMutationHeaders() },
      ),
      mockSavedTrip.itinerary_id,
      deps,
    );
    expect(delOne.status).toBe(204);
  });
});
