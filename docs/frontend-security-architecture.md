# Frontend Security Architecture (Phase F1.3 Implementation)

This document reflects the implemented server-side Backend-for-Frontend (BFF) security boundary under `frontend/src/app/api/bff/` and `frontend/src/server/`.

## 1. Local Binding, Host, Origin & CSRF Protection

- **Loopback Binding:** `frontend/package.json` binds `next dev` and `next start` strictly to `127.0.0.1:3000`. FastAPI remains bound to `127.0.0.1:8000`.
- **Server-Only Configuration (`src/server/config.ts`):**
  - `SMART_ITINERARY_BACKEND_URL` (default `http://127.0.0.1:8000`) must be an `http:` or `https:` loopback origin (`127.0.0.1`, `localhost`, `::1`) without credentials or path prefixes.
  - `BFF_GALLERY_VAULT_PATH` (default `.data/gallery-vault.enc.json`) is checked to reside outside `public/` and `.next/`.
  - `ITINERARY_ACCESS_KEY` and `BFF_GALLERY_SECRET` (minimum `16` chars) are read exclusively server-side and fail safely with `503` (`bff_itinerary_key_missing` / `bff_vault_secret_missing`) when missing on protected calls.
- **Host, Origin & CSRF (`src/server/security.ts`):**
  - All BFF requests validate a loopback `Host` header (`403 forbidden_host`).
  - State-changing requests (`POST`, `DELETE`) verify `Sec-Fetch-Site` (`same-origin` or `none` when supplied), loopback `Origin` or `Referer` against `BFF_ALLOWED_ORIGINS` (`403 forbidden_origin` / `missing_origin`), and `X-Requested-With: SmartItinerary` (`403 csrf_validation_failed`).
  - UUID identifiers (`itinerary_id`, `gallery_id`, `image_id`), image `variant` (`file` | `thumbnail`), pagination bounds (`limit` `1–50`, `offset` `0–10000`), and query parameter allowlists are strictly enforced before upstream requests.
- **Loopback Header Hygiene (`src/server/upstream-client.ts`):** Outbound `fetch()` calls construct fresh `Headers` bags and never forward browser-supplied `x-itinerary-key`, `x-gallery-key`, `forwarded`, `x-forwarded-for`, `host`, or `cookie` headers.

## 2. Persistent Gallery Credential Vault (`src/server/gallery-vault.ts`)

- **Encryption at Rest:** Gallery access keys returned by `POST /api/v1/itineraries/images/manual/galleries` are encrypted with **AES-256-GCM** using a 32-byte key derived via `crypto.hkdfSync("sha256", BFF_GALLERY_SECRET, ...)` and stored in `.data/gallery-vault.enc.json` (gitignored).
- **Ownership & Session Binding:** Each vault entry binds `galleryId` + `accessKey` to `(ownerHash, sessionId)`, where `ownerHash = sha256(ITINERARY_ACCESS_KEY)` (or `"local-anonymous"` when unset) and `sessionId` is stored in an HMAC-SHA256 signed, `HttpOnly`, `SameSite=Lax` cookie (`si_session`).
- **Concurrency, Atomic Writes & Windows ACLs:** Writes serialize through an in-process async mutex (`withVaultLock`), flush to a temp file (`0o600`), atomically rename with Windows `EPERM`/`EBUSY` backoff, and apply `icacls <path> /inheritance:r /grant:r <USERNAME>:(F)` on Windows.
- **Failure Policy:** Missing vault keys return `404 gallery_key_unavailable`; cross-owner or cross-session attempts return `403 gallery_access_denied`; corrupted ciphertext returns `503 gallery_vault_corrupted` without wiping the vault or silently creating replacement galleries.

## 3. Explicit Endpoint Allowlist

Fourteen explicit App Router route files under `frontend/src/app/api/bff/` map 1:1 to the 15 FastAPI endpoints (with `GET` & `DELETE` sharing `saved/[itineraryId]/route.ts`):

- System: `/api/bff/health`, `/api/bff/status`, `/api/bff/status/database`
- Travel Validation: `/api/bff/travel-requirements/validate` (`256 KiB` JSON cap)
- Planning & Generation: `/api/bff/itineraries/plan` (`300,000ms` default timeout, `Idempotency-Key` coordination, preserves `503 persistence_failed` drafts), `/api/bff/itineraries/generate` (`200,000ms` default timeout)
- Images: `/api/bff/itineraries/images` (`2 MiB` JSON cap, rewrites manual URLs to same-origin `/api/bff/manual/...` while preserving Wikimedia attribution/license metadata)
- Saved History: `/api/bff/itineraries/saved` (supports optional `?hydrate=true` bounded parallel hydration), `/api/bff/itineraries/saved/[itineraryId]` (`GET` / `DELETE`), `/api/bff/itineraries/saved/[itineraryId]/galleries`
- Manual Galleries: `/api/bff/manual/galleries`, `/api/bff/manual/[galleryId]` (multipart field `photograph`, `5 MiB` file / `5.5 MiB` total cap, JPEG/PNG/WebP MIME + magic-byte validation), `/api/bff/manual/[galleryId]/[imageId]/[variant]` (`image/jpeg` stream, `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`), `/api/bff/manual/[galleryId]/[imageId]` (`DELETE`)

## 4. Local Trust Model Limitations

- Intended strictly for single-owner local loopback development.
- Does not implement multi-user authentication, OAuth/JWT, password rotation, or distributed Redis idempotency.
- Process-local idempotency coordination in `src/server/idempotency.ts` does not survive Next.js restarts or multi-worker deployments; a `504` timeout guides the client to check saved trip history before re-submitting.
- Manual galleries created outside this BFF (e.g., via Swagger UI) do not have credentials in `.data/gallery-vault.enc.json` and return `404 gallery_key_unavailable`.
