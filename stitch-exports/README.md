# Stitch Exports Reference (`projects/17012829484247176188`)

This directory stores retrieved artifacts from the Google Stitch project **Smart Itinerary Travel Planner** (`DESIGN_V2`) separately from frontend implementation code.

> **Security & Provenance Note:** Exported HTML files are visual design references only—not trusted executable production code. Expiring signed URLs (`downloadUrl`) have been redacted.

## Retrieved in Phase F1.1 / F1.2

- `project.json` — Project metadata, `screenInstances` manifest, and `DESIGN_SYSTEM_INSTANCE` reference (signed `downloadUrl` redacted).
- `screens-list.json` — All 8 desktop screens (`1280px` width) with node IDs, titles, and `htmlCode` resource names.
- `design-system/DESIGN.md` — Complete editorial design system specification (`Smart Itinerary — The Cinematic Travel Journal`).
- `design-system/tokens.json` — Exact 26 color tokens, light/dark surface tokens, 13 typography tokens, 6 radius tokens, and 7 spacing tokens.
- `design-system/identity.json` — Brand identity, voice, terminology, and editorial guardrails.
- `design-system/manifest.json` & `design-system/components/*.html` — Canonical HTML sticker sheets for `button`, `card`, `chip`, `input-field`, `modal`, and `tabs`.
- `screens/*.meta.json` — `get_screen` metadata for screens `1a`, `2`, `3`, `4`, `5`, and `6` (all reported `screenshot: {}`).

## Unavailable (Requires Stitch MCP Reconnection or Manual Export)

The Stitch MCP connection failed mid-session (`server name stitch failed to load: sending "tools/call": failed to read body: context canceled`), and Chrome DevTools remote debugging was unavailable (`DevToolsActivePort` ENOENT). The following files must be exported from `https://stitch.withgoogle.com/projects/17012829484247176188` before implementing screens in Phase F1.5–F1.9:

1. `screens/node_14706387421292328555.html` (+ screenshot) — **1a. Landing Page — Amber Fort Dawn** (`1280×3984`)
2. `screens/node_6680856636638888727.html` (+ screenshot) — **2. Smart Trip Planner** (`1280×1152`)
3. `screens/node_6759219263558724818.html` (+ screenshot) — **3. Travel Preferences** (`1280×1114`)
4. `screens/node_9311791952358313380.html` (+ screenshot) — **4. Review Your Journey** (`1280×1130`)
5. `screens/node_1074353308201177516.html` (+ screenshot) — **5. Crafting Your Journey (AI Loading)** (`1280×1024`)
6. `screens/node_15175424041709660666.html` (+ screenshot) — **6. Generated Itinerary Results** (`1280×1170`)
7. `screens/node_8690165281040776245.meta.json`, `.html` (+ screenshot) — **7. Attractions & Photo Galleries** (`1280×1425`)
8. `screens/node_640018475057757134.meta.json`, `.html` (+ screenshot) — **8. My Trips (Travel Journal)** (`1280×1024`)

## Updated in Phase F1.4.1 (Manually Supplied HTML Exports)

All eight screen HTML exports were manually supplied under `stitch-exports/screens/` (preserved unmodified) and rendered locally in an isolated Chromium context at `1280px` desktop (`stitch-exports/reference-screenshots/01-landing.png`–`08-my-trips.png`) plus `768px` tablet and `390px` mobile (`stitch-exports/reference-screenshots/responsive/`):

1. `screens/1a._landing_page_amber_fort_dawn/code.html` → `reference-screenshots/01-landing.png`
2. `screens/2._smart_trip_planner/code.html` → `reference-screenshots/02-trip-planner.png`
3. `screens/3._travel_preferences/code.html` → `reference-screenshots/03-travel-preferences.png`
4. `screens/4._review_your_journey/code.html` → `reference-screenshots/04-review-journey.png`
5. `screens/5._crafting_your_journey_ai_loading/code.html` → `reference-screenshots/05-generation.png`
6. `screens/6._generated_itinerary_results/code.html` → `reference-screenshots/06-itinerary-results.png`
7. `screens/7._attractions_photo_galleries/code.html` → `reference-screenshots/07-attractions-gallery.png`
8. `screens/8._my_trips_travel_journal/code.html` → `reference-screenshots/08-my-trips.png`

> **Asset Status Note:** Original Stitch screenshots remain unavailable, and embedded `https://lh3.googleusercontent.com/aida/...` image URLs redirect to Google sign-in (`net::ERR_BLOCKED_BY_ORB`) without interactive credentials. See [phase-f1-4-1-report.md](file:///d:/Smart-itinerary/docs/phase-f1-4-1-report.md) for the full audit and design-to-backend adjustments (including removal of the `Images per attraction` user setting).
