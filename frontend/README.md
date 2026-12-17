# Smart Itinerary Frontend

Next.js 16 App Router frontend implementing **The Cinematic Travel Journal** design system on top of a server-side Backend-for-Frontend (`/api/bff/*`).

## Requirements

- Node.js 20+ / npm (verified on Windows 11 with Playwright Chromium)
- Running FastAPI backend bound to `http://127.0.0.1:8000` (see root [README.md](../README.md))

## Environment Configuration

Copy `.env.example` to `.env.local` and configure private values locally (never prefix private keys with `NEXT_PUBLIC_`, and never commit `.env.local` or `.data/`):

```powershell
Set-Location 'D:\Smart-itinerary\frontend'
Copy-Item .env.example .env.local -Force
```

Required variables:

- `SMART_ITINERARY_BACKEND_URL=http://127.0.0.1:8000` (loopback only unless a non-loopback configuration is explicitly permitted)
- `ITINERARY_ACCESS_KEY=<matching backend ITINERARY_ACCESS_KEY>`
- `BFF_GALLERY_SECRET=<stable high-entropy secret, minimum 32 characters>`
- `BFF_GALLERY_VAULT_PATH=.data/gallery-vault.enc.json` (AES-256-GCM encrypted store with owner-restricted Windows ACLs)
- `BFF_ALLOWED_ORIGINS=http://127.0.0.1:3000,http://localhost:3000`
- `BFF_PLAN_TIMEOUT_MS=300000`

## Starting Locally (Windows PowerShell)

1. Start PostgreSQL and FastAPI on `127.0.0.1:8000`:

```powershell
Set-Location 'D:\Smart-itinerary\backend'
.\.venv\Scripts\python.exe -m app
```

2. In a second PowerShell window, build and start Next.js on `127.0.0.1:3000` (production mode or `npm run dev` for local iteration):

```powershell
Set-Location 'D:\Smart-itinerary\frontend'
npm run build
if ($LASTEXITCODE) { throw 'Frontend build failed.' }
npm run start
```

3. Open `http://127.0.0.1:3000`.

Note: Stop any process listening on port `3000` before running `npm run test:e2e`, because Playwright launches its own dedicated Next.js server with `SMART_ITINERARY_DEV_LAB=1` and `reuseExistingServer: false`.

## Verification Commands

```powershell
Set-Location 'D:\Smart-itinerary\frontend'
npm run typecheck
npm run lint
npm run test:unit
npm run build
npm run test:e2e
```

## Architecture & Known Limitations

- **Automatic Photography (`images_per_site: 8`)**: Destination photographs are retrieved automatically up to a maximum of 8 images per attraction. Fewer or zero images are valid outcomes, and no user-facing image quantity control is exposed.
- **Gallery Session Binding & Vault**: Manual gallery access keys are stored server-side in `BFF_GALLERY_VAULT_PATH` and bound to both `ownerHash` and the `HttpOnly` `si_session` cookie. Clearing browser cookies, changing `BFF_GALLERY_SECRET`, or accessing galleries created externally via Swagger makes those manual gallery keys unavailable (`403` / `404`), and the frontend never silently creates replacement galleries.
- **No Standalone Manual Gallery Metadata List / Gallery Delete Endpoint**: FastAPI stores `manual_gallery_ids` per saved itinerary without a standalone metadata listing route for manual photos or standalone gallery deletion; discovering pre-existing uploads in a fresh tab uses an explicit combined photo search (`POST /api/bff/itineraries/images`), and deleting a single manual photo removes that image while empty galleries remain in PostgreSQL.
- **Local Single-Owner Trust Model**: Intended for loopback development only; production deployment requires per-user authentication and key management.
