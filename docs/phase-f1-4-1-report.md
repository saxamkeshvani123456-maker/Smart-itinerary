# Phase F1.4.1 Report — Automatic Photography and Final Stitch Design Verification

**Date:** 2026-12-17  
**Scope:** Fully automatic `images_per_site: 8` retrieval policy, variable 0–8 photography presentation, non-sightseeing icon fallback, isolated Playwright verification of the eight manually supplied Stitch HTML exports, asset & compatibility audit, and documentation updates.  
**Backend Impact:** None (`backend/` and PostgreSQL schemas remain unmodified; original Stitch HTML exports under `stitch-exports/screens/` remain unmodified).

---

## 1. Automatic Photograph Retrieval Implementation

- **Centralized policy constant (`frontend/src/lib/api/guards.ts`):**
  - Defined `AUTOMATIC_IMAGES_PER_SITE = 8 as const` (with `MAX_IMAGES_PER_SITE` aliased to `AUTOMATIC_IMAGES_PER_SITE`).
  - Added `buildAutomaticPlanRequest(requirements)` and `buildAutomaticImageRetrievalRequest(request)` to attach `images_per_site: 8` internally without exposing any client image-count preference.
  - Preserved `toTravelRequirementsInput(request)` to strip `images_per_site` from client payloads targeting `/validate` or `/generate`.
- **Variable gallery extraction & destination-ID association (`frontend/src/lib/api/guards.ts`, `frontend/src/lib/api/photo-records.ts`):**
  - Added pure `PhotoRecord` module (`photo-records.ts`) shared between server helpers and client photo components.
  - Added `toPhotoRecordsFromRetrieved(retrieved, attractionName)` supporting `0`–`8` automatic photographs (plus `0`–`8` manual uploads), deduplicating by `src` so photographs are never duplicated or padded to reach a target.
  - Added `ACTIVITY_FALLBACK_ICONS`, `getActivityFallbackIcon(activityType)`, and `resolveActivityVisual(activity, itinerary, automaticImages)` joining `activity.destination_id` to attraction galleries (`destination_type === "attraction"`) while mapping `meal` (`restaurant`), `transportation` (`directions_transit`), `rest` (`hotel`), `check_in`/`checkout` (`luggage`), and `leisure` (`explore`) to Material Symbols Outlined icons.
- **Photography & activity card components (`frontend/src/components/photography/photo-primitives.tsx`, `frontend/src/components/ui/card.tsx`):**
  - Updated `ResponsiveThumbnailGrid` to adapt column geometry cleanly for `1`, `2`, `3`, and `4`–`8` photographs, and to render `MissingPhotoPlaceholder` with optional `Retry Photo Search` (`onRetrySearch`) and `Add Your Own Photo` (`onAddManualPhoto`) recovery actions when `photos.length === 0`.
  - Updated `ActivityCard` to display the activity-type editorial icon inline and render an icon badge when no attraction thumbnail is present.
- **Updated offline fixtures (`frontend/src/lib/fixtures/images.ts`):**
  - Extended fixtures to represent 8 automatic photographs (`mockFoundAttractionImage`), 3 partial photographs (`mockPartialAttractionImage`), 1 photograph (`mockSingleAttractionImage`), 0 missing (`mockMissingAttractionImage`), and 0 unavailable (`mockUnavailableAttractionImage`), without making live Wikimedia or Gemini API calls.

---

## 2. Removed or Excluded User-Facing Controls

- No "Images per attraction" slider or image-count control exists anywhere in `frontend/src/` (`Button`, `FormControls`, `ComponentMotionLab`) or API client state builders; confirmed via Playwright E2E check (`await expect(page.getByText(/images per attraction/i)).toHaveCount(0)`).
- Explicitly flagged the Stitch HTML controls in Screen 3 (`3._travel_preferences/code.html`) and Screen 4 (`4._review_your_journey/code.html`) as overridden and excluded from Phase F1.6–F1.7 implementation specifications (see Section 8).

---

## 3. Internal API Configuration

Server-side BFF route handlers (`frontend/src/server/bff-core-handlers.ts`) enforce the automatic photography policy regardless of client input:

- `handleValidateTravelRequirements` (`POST /api/bff/travel-requirements/validate`) and `handleGenerateItinerary` (`POST /api/bff/itineraries/generate`) sanitize incoming JSON bodies via `toTravelRequirementsInput()`, stripping any `images_per_site` key before forwarding to FastAPI (`extra="forbid"`).
- `handlePlanItinerary` (`POST /api/bff/itineraries/plan`) and `handleRetrieveImages` (`POST /api/bff/itineraries/images`) overwrite/inject `images_per_site: AUTOMATIC_IMAGES_PER_SITE` (`8`) server-side prior to request fingerprinting (`fingerprintPlanPayload`) and upstream transmission.
- `openapi.ts` remains cleanly generated from `openapi.json` with zero manual edits.

---

## 4. Test Results

All checks executed and passed after the final Phase F1.4.1 edits:

| Check | Command | Observed Result |
| --- | --- | --- |
| TypeScript | `npm run typecheck` (`tsc --noEmit`) | Passed (`0` errors) |
| ESLint | `npm run lint` (`eslint .`) | Passed (`0` errors, `0` warnings) |
| Unit & Component Tests | `npm run test:unit` (`vitest run`) | Passed (`4` files, `37` tests: `foundation.test.ts` 9, `bff-routes.test.ts` 8, `bff-security-vault.test.ts` 10, `components.test.tsx` 10) |
| Production Build | `npm run build` (`next build`) | Passed (`0` warnings; `/` + `/_not-found` + `/icon.svg` + `14` `/api/bff/*` routes) |
| Browser E2E & A11y | `npm run test:e2e` (`playwright test`) | Passed (`7/7` tests in `19.8s` across `360px`–`1440px`, interactive tabs/dialogs/lightbox/chips/toast, `0` "Images per attraction" controls, `Retry Photo Search` & `Add Your Own Photo` recovery, `prefers-reduced-motion: reduce`, live BFF CSRF `403`, `0` axe-core violations) |
| Immutability & Secrets | `git status --short backend/`, `git diff --stat stitch-exports/screens/`, secret grep | `0` backend changes, `0` changes to original Stitch HTMLs, `0` secret matches |

---

## 5. Located Stitch HTML File Inventory

All eight screen HTML exports were located under `stitch-exports/screens/` alongside `smart_itinerary_cinematic_travel_journal.md` and `node_*.meta.json`, and preserved unmodified:

| # | Screen Title | Located Original HTML Path |
| --- | --- | --- |
| 1 | Landing Page — Amber Fort Dawn | `stitch-exports/screens/1a._landing_page_amber_fort_dawn/code.html` |
| 2 | Smart Trip Planner | `stitch-exports/screens/2._smart_trip_planner/code.html` |
| 3 | Travel Preferences | `stitch-exports/screens/3._travel_preferences/code.html` |
| 4 | Review Your Journey | `stitch-exports/screens/4._review_your_journey/code.html` |
| 5 | Crafting Your Journey | `stitch-exports/screens/5._crafting_your_journey_ai_loading/code.html` |
| 6 | Generated Itinerary Results | `stitch-exports/screens/6._generated_itinerary_results/code.html` |
| 7 | Attractions & Photo Galleries | `stitch-exports/screens/7._attractions_photo_galleries/code.html` |
| 8 | My Trips — Travel Journal | `stitch-exports/screens/8._my_trips_travel_journal/code.html` |

---

## 6. Successfully Rendered Reference Screenshots

Using an isolated Playwright Chromium verification harness (`frontend/scripts/verify-stitch-references.mjs`) with zero cookies/credentials and strict domain allowlisting (`cdn.tailwindcss.com`, `fonts.googleapis.com`, `fonts.gstatic.com`, `lh3.googleusercontent.com/aida/`), all eight screens rendered and produced **locally rendered reference screenshots** (not original Stitch screenshots) with `overflowX = false` across `1280px`, `768px`, and `390px`:

- Desktop (`1280px`) primary references in `stitch-exports/reference-screenshots/`:
  - `01-landing.png` (`3987px` height, 6 fonts loaded)
  - `02-trip-planner.png` (`1156px` height, 5 fonts loaded)
  - `03-travel-preferences.png` (`1117px` height, 6 fonts loaded)
  - `04-review-journey.png` (`1132px` height, 6 fonts loaded)
  - `05-generation.png` (`1024px` height, 5 fonts loaded)
  - `06-itinerary-results.png` (`1173px` height, 6 fonts loaded)
  - `07-attractions-gallery.png` (`1427px` height, 5 fonts loaded)
  - `08-my-trips.png` (`1024px` height, 4 fonts loaded)
- Responsive captures (`768px` tablet and `390px` mobile for all 8 screens) saved in `stitch-exports/reference-screenshots/responsive/`, plus raw DOM/network audit output in `stitch-exports/reference-screenshots/render-audit.json`.

---

## 7. Missing Assets and Rendering Limitations

Visual inspection and DOM/network telemetry (`render-audit.json`) recorded the following asset gaps without replacing or redesigning the original HTML files:

1. **Session-gated Stitch sample photography (`24` broken images):** Every `<img src="https://lh3.googleusercontent.com/aida/...">` across Screens `1a` (`5`), `2` (`1`), `3` (`1`), `6` (`5`), `7` (`8`), and `8` (`4`) redirected to `https://accounts.google.com/ServiceLogin?...` (`net::ERR_BLOCKED_BY_ORB`, `naturalWidth: 0`). Screens `4` and `5` contain `0` `<img>` tags and rendered completely intact.
2. **Missing relative prototype assets:** Screen `6` (`6._generated_itinerary_results/code.html` lines 268–271) and metadata attributes in Screens `1a` and `7` reference relative paths (`../../images/attraction_fushimi.jpg`, `../../images/attraction_kinkakuji.jpg`, `../../images/attraction_todaiji.jpg`, `../../images/neutral_landscape_illustration.jpg`, `../../images/hero_*.jpg`) that are absent from `stitch-exports/`.
3. **Compass SVG inner fill bug in Screen 5:** In `5._crafting_your_journey_ai_loading/code.html` (lines 185–188), the compass `<svg>` and its concentric inner `<circle>` elements omit `fill="none"`, causing the compass dial background to render solid black in Chromium instead of Warm Ivory `#FEFCF6`.

---

## 8. Required Design-to-Backend Adjustments

All eight Stitch HTML exports were audited against OpenAPI/backend constraints and approved architecture rules. The following adjustments must be applied in frontend implementation phases (without modifying original Stitch `.html` exports):

| Screen(s) | Stitch Reference Behavior | Required Implementation Adjustment |
| --- | --- | --- |
| Screens `3` & `4` | Includes `#images-per-site` range slider (`1–8, default 4`) and review row `Images per attraction: 4 photographs` | **Remove completely** per F1.4.1 Part A; send internal `images_per_site: 8` on `/plan` and `/images` and strip it from `/validate` & `/generate`. |
| Screen `5` | Copy reads *"...attraction photographs requested, this may take a moment"* + compass SVG lacks `fill="none"` | Adjust wording to remove user photograph-count implication; keep indeterminate progress bar with zero fake percentages; add `fill="none"` on concentric compass `<circle>` rings. |
| Screen `6` | Top `Sample Journal & Outcome States` preview bar + broken `../../images/*.jpg` switcher paths + hardcoded sample itinerary | Exclude prototype outcome switcher bar; map `draft`, `clarification_required`, `infeasible`, `persistence_failed` (503 usable draft), and `error` directly from live BFF responses; bind hero switcher and activity photos exclusively via `destination_id` (`<= 8` automatic + manual). |
| Screen `7` | Shows `Retry Photo Search` and `Add Your Own Photo`, but omits manual photo delete and vault-unavailable feedback; implies `4` photo groups | Support `0`–`8` automatic photographs + up to `8` manual photographs without padding; wire `DELETE /api/bff/manual/{galleryId}/{imageId}` and explicit unavailable/recovery messaging for Swagger-created galleries missing a vault entry. |
| Screen `8` | Top `Saved Trips / Loading / Empty / History Unavailable` preview switcher + inline `onclick="location.reload()"` + sample cards | Render live paginated `/api/bff/itineraries/saved?hydrate=true` state without switcher tabs; show neutral `MissingPhotoPlaceholder` when `coverImage` is null; use React retry callback instead of `location.reload()`. |
| All Screens | Fixed `min-h-[1024px]` canvas markers, relative `.html` hrefs, Tailwind Play CDN, Google Font `<link>` tags | Replace with `min-h-screen`, App Router paths (`/`, `/plan`, `/plan/preferences`, `/plan/review`, `/plan/generating`, `/itineraries/current`, `/itineraries/[id]`, `/trips`), Tailwind v4 tokens (`globals.css`), `next/font/google`, and local `material-symbols`. |

Confirmed compliant across all eight Stitch exports: **zero** fabricated progress percentages, **zero** interactive geographical maps, **zero** budget/currency UI, **zero** fake login/profile UI, and **zero** unsupported booking actions.

---

## 9. Readiness for Phase F1.5

**Ready to proceed to Phase F1.5 (Navigation Shell and Landing Page Implementation).**  
Previous reports ([phase-f1-2-report.md](file:///d:/Smart-itinerary/docs/phase-f1-2-report.md), [phase-f1-3-report.md](file:///d:/Smart-itinerary/docs/phase-f1-3-report.md), [phase-f1-4-report.md](file:///d:/Smart-itinerary/docs/phase-f1-4-report.md), and [stitch-exports/README.md](file:///d:/Smart-itinerary/stitch-exports/README.md)) have been updated with verified Stitch HTML file availability and asset audit references. For Landing Page (`1a`) implementation in Phase F1.5, destination hero/editorial photography will require locally bundled licensed assets (or an explicit Wikimedia/approved placeholder fallback for static marketing slots) because `lh3.googleusercontent.com/aida/...` Stitch preview URLs require Google login and fail in unauthenticated browsers.
