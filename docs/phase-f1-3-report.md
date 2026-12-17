# Smart Itinerary — Phase F1.3 Completion Report

**Phase:** F1.3 — Secure Server-Side BFF and Persistent Gallery Credential Store  
**Status:** Complete and verified (`tsc --noEmit`, ESLint, 25 Vitest tests, `next build`, and 6 Playwright tests). Backend files, PostgreSQL schemas, and existing saved trips remain untouched.

---

## 1. Implemented BFF Endpoints

Fourteen explicit App Router route handlers under `frontend/src/app/api/bff/` map 1:1 to all 15 FastAPI endpoints (no catch-all proxy):

| BFF Route | Methods | Upstream FastAPI Endpoint | Key Controls |
|---|---|---|---|
| `/api/bff/health` | `GET` | `GET /health` | `5s` timeout, loopback host check |
| `/api/bff/status` | `GET` | `GET /api/v1/status` | `5s` timeout, no query params |
| `/api/bff/status/database` | `GET` | `GET /api/v1/status/database` | `5s` timeout, preserves `503` |
| `/api/bff/travel-requirements/validate` | `POST` | `POST /api/v1/travel-requirements/validate` | Origin/CSRF, `256 KiB` body cap |
| `/api/bff/itineraries/plan` | `POST` | `POST /api/v1/itineraries/plan` | `X-Itinerary-Key`, `Idempotency-Key`, `300s` timeout, preserves `503 persistence_failed` draft |
| `/api/bff/itineraries/generate` | `POST` | `POST /api/v1/itineraries/generate` | Origin/CSRF, optional `X-Itinerary-Key`, `200s` timeout |
| `/api/bff/itineraries/images` | `POST` | `POST /api/v1/itineraries/images` | Optional `itinerary_id`/`gallery_id` UUIDs, rewrites manual URLs |
| `/api/bff/itineraries/saved` | `GET` | `GET /api/v1/itineraries/saved` | `X-Itinerary-Key`, `limit` `1–50`, `offset` `0–10000`, optional `?hydrate=true` |
| `/api/bff/itineraries/saved/[itineraryId]` | `GET`, `DELETE` | `GET`/`DELETE /api/v1/itineraries/saved/{id}` | Strict UUID, `X-Itinerary-Key`, invalidates hydration cache on `204` |
| `/api/bff/itineraries/saved/[itineraryId]/galleries` | `POST` | `POST /api/v1/itineraries/saved/{id}/galleries` | Injects both `X-Itinerary-Key` and vaulted `X-Gallery-Key` |
| `/api/bff/manual/galleries` | `POST` | `POST /api/v1/itineraries/images/manual/galleries` | Mints signed `si_session`, stores `access_key` in vault, returns `{ gallery_id }` only |
| `/api/bff/manual/[galleryId]` | `POST` | `POST /api/v1/itineraries/images/manual/{id}` | Multipart field `photograph`, `5 MiB` file / `5.5 MiB` total cap, JPEG/PNG/WebP magic-byte check |
| `/api/bff/manual/[galleryId]/[imageId]/[variant]` | `GET` | `GET /api/v1/itineraries/images/manual/{id}/{img}/{variant}` | `file`\|`thumbnail` enum, injects `X-Gallery-Key`, streams `image/jpeg` |
| `/api/bff/manual/[galleryId]/[imageId]` | `DELETE` | `DELETE /api/v1/itineraries/images/manual/{id}/{img}` | Origin/CSRF, vault ownership check, `204` |

---

## 2. Server-Side Directory Architecture

```text
frontend/src/
├── app/api/bff/                  # 14 explicit App Router route handlers (nodejs runtime, force-dynamic)
├── lib/api/
│   ├── generated/openapi.ts      # Auto-generated OpenAPI TypeScript schema
│   ├── types.ts                  # Ergonomic type aliases
│   ├── guards.ts                 # Limits, images_per_site stripping, activity-destination joins
│   └── saved-cards.ts            # HydratedTripSummary extraction & cover photo selection
└── server/
    ├── bff-spec.ts               # Upstream path allowlist, timeout defaults, loopback checks
    ├── config.ts                 # Server-only validated env config & fail-safe key assertions
    ├── logger.ts                 # Secret-redacting structured JSON logger
    ├── security.ts               # Host/Origin/CSRF checks, UUID/query validation, signed si_session
    ├── gallery-vault.ts          # AES-256-GCM persistent vault, mutex lock, atomic writes, Windows ACLs
    ├── idempotency.ts            # Single-flight planning deduplication & fingerprint conflict guard
    ├── upstream-client.ts        # Centralized loopback fetch client, timeout/503 preservation
    ├── url-rewriter.ts           # Rewrites upstream manual URLs to same-origin /api/bff/manual/...
    ├── saved-hydration.ts        # Bounded concurrency (default 4) & owner-scoped private TTL cache
    ├── bff-core-handlers.ts      # System, validation, planning, images, and saved trip handlers
    └── bff-manual-handlers.ts    # Manual gallery creation, upload, JPEG streaming, and deletion
```

---

## 3. Configuration Instructions (No Credentials Exposed)

Copy [frontend/.env.example](file:///d:/Smart-itinerary/frontend/.env.example) to `frontend/.env.local` (gitignored). Never expose server secrets with `NEXT_PUBLIC_`, and never copy `GEMINI_API_KEY` or `DB_PASSWORD` into the frontend environment:

- `SMART_ITINERARY_BACKEND_URL`: Loopback FastAPI URL (`http://127.0.0.1:8000`). Non-loopback URLs fail config validation.
- `ITINERARY_ACCESS_KEY`: Matches the backend's local `ITINERARY_ACCESS_KEY` (kept strictly server-side).
- `BFF_GALLERY_SECRET`: Local secret (`>= 16` chars) used for HKDF key derivation (AES-256-GCM vault + HMAC-SHA256 `si_session` cookies).
- `BFF_GALLERY_VAULT_PATH`: Vault file path outside `public/` and `.next/` (default `.data/gallery-vault.enc.json`, gitignored).
- `BFF_ALLOWED_ORIGINS`: Allowed local origins (default `http://127.0.0.1:3000,http://localhost:3000`).
- `BFF_PLAN_TIMEOUT_MS`: Default `300000` (300 seconds).
- `BFF_GENERATE_TIMEOUT_MS` (`200000`), `BFF_IMAGE_TIMEOUT_MS` (`45000`), `BFF_CRUD_TIMEOUT_MS` (`20000`), `BFF_HYDRATION_CONCURRENCY` (`4`).

---

## 4. Gallery Credential Storage Mechanism

Implemented in [gallery-vault.ts](file:///d:/Smart-itinerary/frontend/src/server/gallery-vault.ts):
- Encrypts gallery entries `{ galleryId, accessKey, ownerHash, sessionId, destinationId, createdAt }` at rest using **AES-256-GCM** with an HKDF-SHA256 key derived from `BFF_GALLERY_SECRET`.
- Survives frontend and backend restarts on disk in `.data/gallery-vault.enc.json`.
- Serializes concurrent writes via an in-process mutex (`withVaultLock`), flushes (`handle.sync()`), atomically renames temp files with Windows `EPERM`/`EBUSY` retry, and applies Windows ACL restrictions (`icacls <path> /inheritance:r /grant:r <USER>:(F)`).
- Missing entries return `404 gallery_key_unavailable`; cross-owner or cross-session reads return `403 gallery_access_denied`; corrupted ciphertext returns `503 gallery_vault_corrupted` without wiping the file or creating replacement galleries.

---

## 5. Security Controls & Local Trust-Model Limitations

Updated in [docs/frontend-security-architecture.md](file:///d:/Smart-itinerary/docs/frontend-security-architecture.md):
- **Enforced:** Loopback server binding (`127.0.0.1:3000`), `Host`/`Origin`/`Referer`/`Sec-Fetch-Site` checks, `X-Requested-With: SmartItinerary` CSRF check on all mutations, signed `HttpOnly` `SameSite=Lax` `si_session` cookies, strict UUID/variant/query-parameter allowlists, bounded body sizes (`256 KiB` / `2 MiB` / `5.5 MiB`), explicit header construction stripping browser `forwarded`/`x-forwarded-for`/`x-itinerary-key`/`x-gallery-key`, `Cache-Control: private, no-store`, and secret redaction.
- **Trust-Model Limitations:** Designed strictly for single-owner local loopback development—not production multi-user authentication. Swagger-created galleries lack entries in `.data/gallery-vault.enc.json` and return `404 gallery_key_unavailable`.

---

## 6. Timeout & Idempotency Behaviour

- Planning (`/api/bff/itineraries/plan`) uses the configurable `300,000ms` deadline (`AbortSignal.timeout`) covering the full request and buffered response body read.
- `LocalPlanningCoordinator` ([idempotency.ts](file:///d:/Smart-itinerary/frontend/src/server/idempotency.ts)) deduplicates concurrent identical submissions, forwards `Idempotency-Key` upstream, preserves `replayed: true`, and rejects changed payloads reusing an active/retained key with `409 idempotency_conflict`.
- Automatic retries are never issued on generation/planning. On `504` timeout, the BFF returns `bff_upstream_timeout` with `check_saved_history: true` so the future UI directs the user to inspect My Trips before retrying. No streaming progress or percentages are fabricated.

---

## 7. Manual Image Delivery Workflow

- `POST /api/bff/manual/galleries` stores `access_key` in the encrypted vault and returns `{ gallery_id }`.
- `POST /api/bff/manual/[galleryId]` verifies session ownership, `multipart/form-data`, field `photograph`, `<= 5 MiB` size, MIME type, and JPEG/PNG/WebP magic bytes before forwarding to FastAPI (which remains authoritative via Pillow).
- `GET /api/bff/manual/[galleryId]/[imageId]/[variant]` verifies ownership, injects `X-Gallery-Key`, validates upstream `image/jpeg`, and streams bytes with `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`.
- `POST /api/bff/itineraries/images` and hydrated `SavedTrip` payloads rewrite upstream manual URLs to same-origin `/api/bff/manual/{galleryId}/{imageId}/{variant}` while preserving Wikimedia/Wikipedia `https://` URLs and full attribution/license metadata.

---

## 8. Saved Trip Hydration Architecture

Implemented in [saved-cards.ts](file:///d:/Smart-itinerary/frontend/src/lib/api/saved-cards.ts) and [saved-hydration.ts](file:///d:/Smart-itinerary/frontend/src/server/saved-hydration.ts):
- `GET /api/bff/itineraries/saved?hydrate=true` fetches `SavedPage`, hydrates visible cards in bounded parallel (`concurrency = 4`) via `GET /api/v1/itineraries/saved/{id}`, deduplicates in-flight detail requests, and caches details in a private owner-scoped TTL cache (`64` entries, `30s` TTL, invalidated on `DELETE` and gallery association).
- Extracts `durationDays`, `travellerCount`, `destinations`, `coverImage` (with attribution/license), and `manualGalleryCount`, falling back cleanly (`hydrationStatus: "fallback"`) if an individual detail request fails. Never calls Gemini.

---

## 9. Error Handling

All responses propagate `X-Request-ID`, preserve FastAPI HTTP status codes (`400`, `403`, `404`, `409`, `413`, `415`, `422`, `502`, `503`, `504`), preserve `ValidationErrorResponse.issues` and `ItineraryErrorResponse` (`generation`/`validation`), and pass through HTTP `503` `outcome: "persistence_failed"` responses with the full usable draft intact. Errors and logs redact secrets via [logger.ts](file:///d:/Smart-itinerary/frontend/src/server/logger.ts).

---

## 10. Security & Integration Test Results

All checks passed after the final edit:
- `npm run typecheck` (`tsc --noEmit`): **Passed (0 errors)**
- `npm run lint` (`eslint .`): **Passed (0 errors)**
- `npm run test:unit` (`vitest run`): **25/25 passed across 3 suites**:
  - `tests/unit/foundation.test.ts` (**8 passed**)
  - `tests/unit/bff-security-vault.test.ts` (**10 passed**: config validation, missing keys, Host/Origin/CSRF, path traversal/query params, signed `si_session`, AES-256-GCM restart persistence, Windows `icacls` verification, concurrent writes, missing/corrupt vault recovery, secret redaction)
  - `tests/unit/bff-routes.test.ts` (**7 passed**: all 15 upstream endpoints, header spoofing protection, `503 persistence_failed` draft preservation, idempotency replay/conflict, shortened-deadline timeout handling, upload MIME/size validation, JPEG streaming, URL rewriting, bounded saved-trip hydration & fallback)
- `npm run build` (`next build`): **Passed (0 warnings, all 14 BFF routes compiled cleanly)**
- `npm run test:e2e` (`playwright test`): **6/6 passed** (4 responsive showcase checks at `390px`, `768px`, `1280px`, `1440px`; `prefers-reduced-motion`; and live Next.js HTTP checks verifying `403 csrf_validation_failed` and `400 invalid_identifier`)
- Secret scan (`frontend/src/app/page.tsx`, `frontend/src/components/`, `frontend/.next/static/`): **0 secret matches**
- Backend immutability (`git status --short backend/`): **Clean (0 changes)**

---

## 11. Remaining Limitations

- Stitch screen `.html` exports (`stitch-exports/screens/*.html`) remain pending for Phases F1.5–F1.9 (does not affect F1.3 or F1.4). *(Phase F1.4.1 update: All 8 manual screen HTML exports have now been supplied and audited under `stitch-exports/screens/`; see [phase-f1-4-1-report.md](file:///d:/Smart-itinerary/docs/phase-f1-4-1-report.md).)*
- Process-local idempotency coordination (`LocalPlanningCoordinator`) and private saved-trip cache (`PrivateSavedTripCache`) do not share state across multiple workers or Next.js restarts.
- Local single-owner trust model is unsuitable for public multi-user deployment without full user authentication and PostgreSQL-backed session/ownership design.

---

## 12. Readiness for Phase F1.4

**Ready to proceed to Phase F1.4 (Design System Primitives & Motion Foundation).** All 14 BFF endpoints, encrypted gallery credential storage, security boundaries, saved-trip hydration, and automated test suites are complete and passing.
