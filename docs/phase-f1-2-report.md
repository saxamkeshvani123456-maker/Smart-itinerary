# Smart Itinerary — Phase F1.2 Completion Report

**Phase:** F1.2 — Stitch Asset Retrieval and Frontend Foundation  
**Status:** Foundation complete and verified (`tsc`, ESLint, Vitest, `next build`, and Playwright across `390px`, `768px`, `1280px`, `1440px` + `prefers-reduced-motion`). Screen `.html` exports from Stitch remain gated on MCP reconnection or manual export before Phase F1.5–F1.9.

---

## 1. Stitch Retrieval Results & File Inventory

Retrieved artifacts from Stitch project `projects/17012829484247176188` (*Smart Itinerary Travel Planner*, `DESIGN_V2`) are preserved outside `frontend/` in [stitch-exports/](file:///d:/Smart-itinerary/stitch-exports/README.md):

| Artifact Path | Contents |
|---|---|
| [project.json](file:///d:/Smart-itinerary/stitch-exports/project.json) | Project metadata, `screenInstances` manifest, `DESIGN_SYSTEM_INSTANCE` reference (`downloadUrl` redacted to prevent committing expiring signed URLs) |
| [screens-list.json](file:///d:/Smart-itinerary/stitch-exports/screens-list.json) | Complete 8-screen inventory (`1280px` desktop `DESIGN` screens) and `htmlCode` resource identifiers |
| [DESIGN.md](file:///d:/Smart-itinerary/stitch-exports/design-system/DESIGN.md) | Complete **Smart Itinerary — The Cinematic Travel Journal** design specification |
| [tokens.json](file:///d:/Smart-itinerary/stitch-exports/design-system/tokens.json) | Structured 26 color tokens, surface map, 13 typography tokens, 6 radius tokens, and 7 spacing tokens |
| [identity.json](file:///d:/Smart-itinerary/stitch-exports/design-system/identity.json) | Brand identity, voice, and terminology guardrails |
| [manifest.json](file:///d:/Smart-itinerary/stitch-exports/design-system/manifest.json) | Canonical component manifest and sticker-sheet definitions |
| `stitch-exports/design-system/components/*.html` | 6 canonical HTML sticker sheets: `button.html`, `card.html`, `chip.html`, `input-field.html`, `modal.html`, `tabs.html` |
| `stitch-exports/screens/*.meta.json` | Individual `get_screen` metadata for screens `1a`, `2`, `3`, `4`, `5`, and `6` (all reported `screenshot: {}`) |

---

## 2. Remaining Unavailable Assets

Supported retrieval methods attempted:
1. **Stitch MCP (`stitch`):** Server crashed mid-session (`server name stitch failed to load: sending "tools/call": failed to read body: context canceled`) and was unavailable in subsequent turns (`unknown tool: "call_mcp_tool"`).
2. **`stitch` CLI:** Not installed on the host.
3. **Browser subagent (`https://stitch.withgoogle.com/projects/17012829484247176188`):** Returned `CONNECTION_ERROR: Could not find DevToolsActivePort for Chrome`.

Exact files requiring Stitch MCP reconnection or manual export from Stitch before implementing screens in Phases F1.5–F1.9:
- `stitch-exports/screens/node_14706387421292328555.html` (+ screenshot) — `1a. Landing Page — Amber Fort Dawn` (`1280×3984`)
- `stitch-exports/screens/node_6680856636638888727.html` (+ screenshot) — `2. Smart Trip Planner` (`1280×1152`)
- `stitch-exports/screens/node_6759219263558724818.html` (+ screenshot) — `3. Travel Preferences` (`1280×1114`)
- `stitch-exports/screens/node_9311791952358313380.html` (+ screenshot) — `4. Review Your Journey` (`1280×1130`)
- `stitch-exports/screens/node_1074353308201177516.html` (+ screenshot) — `5. Crafting Your Journey (AI Loading)` (`1280×1024`)
- `stitch-exports/screens/node_15175424041709660666.html` (+ screenshot) — `6. Generated Itinerary Results` (`1280×1170`)
- `stitch-exports/screens/node_8690165281040776245.meta.json`, `.html` (+ screenshot) — `7. Attractions & Photo Galleries` (`1280×1425`)
- `stitch-exports/screens/node_640018475057757134.meta.json`, `.html` (+ screenshot) — `8. My Trips (Travel Journal)` (`1280×1024`)

---

## 3. Frontend Architecture

Isolated Next.js 16 App Router workspace created in `d:\Smart-itinerary\frontend` (Node `v24.15.0`, npm `11.12.1`), with zero backend modifications:

```text
frontend/
├── src/
│   ├── app/
│   │   ├── layout.tsx          # Playfair Display, Inter, Material Symbols Outlined, Warm Ivory canvas
│   │   ├── globals.css         # Tailwind v4 @theme + exact Stitch tokens + motion/a11y rules
│   │   ├── icon.svg            # Brand compass favicon (Deep Forest / Warm Ivory / Warm Clay)
│   │   ├── page.tsx            # Temporary Phase F1.2 Design Token Showcase
│   │   └── api/bff/README.md   # Phase F1.3 BFF route slot
│   ├── components/
│   │   ├── ui/                 # Foundational primitives (button.tsx, input-field.tsx, icon.tsx, motion-status.tsx)
│   │   ├── layout/README.md    # Phase F1.5 shell slot
│   │   ├── planner/README.md   # Phases F1.6–F1.7 wizard & outcome slot
│   │   ├── itinerary/README.md # Phase F1.8 results timeline slot
│   │   ├── galleries/README.md # Phase F1.9 photo gallery & upload slot
│   │   └── trips/README.md     # Phase F1.9 saved trips journal slot
│   ├── lib/
│   │   ├── api/                # generated/openapi.ts, types.ts, guards.ts
│   │   ├── fixtures/           # Schema-compatible mock data (travel-validation, plan-outcomes, images, saved-trips)
│   │   └── motion/             # tokens.ts (Stitch durations, easings, reduced-motion & ViewTransition probes)
│   └── server/
│       └── bff-spec.ts         # Server-only BFF allowlist, 300s timeout config, loopback checks
└── tests/
    ├── unit/foundation.test.ts
    └── e2e/showcase.spec.ts
```

---

## 4. Installed Dependency Versions

Verified via `frontend/package.json` and `frontend/package-lock.json` (`npm audit`: **0 vulnerabilities**):

- **Runtime:** `next@16.5.3`, `react@19.3.1`, `react-dom@19.3.1`, `material-symbols@0.51.0`
- **Dev & Tooling:** `typescript@5.9.3`, `tailwindcss@4.3.5`, `@tailwindcss/postcss@4.3.5`, `eslint@9.39.5`, `eslint-config-next@16.5.3`, `openapi-typescript@7.13.0`, `vitest@5.1.2`, `@playwright/test@1.66.0`, `@axe-core/playwright@4.14.1`, `@types/node@24.19.5`, `@types/react@19.3.4`, `@types/react-dom@19.3.0`
- **Deferred to Later Phases:** `motion`, `gsap`, `sonner`, `@base-ui/react`, `@tanstack/react-query`, `zod` (per Step 1 scope).

---

## 5. Design Token Implementation

Implemented in [globals.css](file:///d:/Smart-itinerary/frontend/src/app/globals.css) and [layout.tsx](file:///d:/Smart-itinerary/frontend/src/app/layout.tsx):
- **Colours:** All 26 Stitch colour tokens (`#F7F5EF` Warm Ivory, `#183E35` Deep Forest, `#B9C7AC` Muted Sage, `#CF9874` Warm Clay, `#202522` Charcoal, tonal containers, outlines, and semantic status pairs). `color-scheme: light` enforced with no dark mode.
- **Typography:** `Playfair_Display` (`500`, `600`) and `Inter` (`400`, `500`, `600`) loaded via `next/font/google`, plus self-hosted `material-symbols/outlined.css`. All 13 type tokens implemented, including responsive mobile/desktop scales for `display-xl` (`32px -> 64px`), `display-lg` (`28px -> 48px`), and `headline-lg` (`24px -> 36px`).
- **Shapes, Spacing & Elevation:** All 6 radius tokens (`4px` to `9999px`), 7 spacing tokens (`4px` to `64px`), `1px` `outline-variant` borders, and `--shadow-editorial`.
- **Motion & Accessibility:** Stitch durations (`150ms`, `320ms`, `700ms`, `18000ms`), `@media (hover: hover) and (pointer: fine)` gating, and `@media (prefers-reduced-motion: reduce)` transform suppression.

---

## 6. Generated API Contracts

Generated [openapi.ts](file:///d:/Smart-itinerary/frontend/src/lib/api/generated/openapi.ts) from [openapi.json](file:///d:/Smart-itinerary/openapi.json) using `openapi-typescript`, wrapped in [types.ts](file:///d:/Smart-itinerary/frontend/src/lib/api/types.ts) and [guards.ts](file:///d:/Smart-itinerary/frontend/src/lib/api/guards.ts):
- `toTravelRequirementsInput()` strips `images_per_site` before `/travel-requirements/validate` and `/itineraries/generate`.
- `isGenerationDurationSupported()` enforces the `14`-day generation ceiling while permitting validation checks above 14 days.
- `isDraftSaved()` handles unsaved drafts including `persistence_failed` outcomes without requiring `itinerary_id`.
- `resolveActivityImages()` joins `activity.destination_id -> Destination -> automatic_images[destination_id]` strictly for `destination_type === "attraction"`.
- `formatActivityTimingSummary()` formats `end_day_offset` and `start_utc_offset_minutes` / `end_utc_offset_minutes`.

---

## 7. Mock Fixtures

Schema-typed fixtures in `frontend/src/lib/fixtures/` verified by TypeScript against `openapi.ts`:
- [travel-validation.ts](file:///d:/Smart-itinerary/frontend/src/lib/fixtures/travel-validation.ts) — `TravelValidationResult` (with `applied_defaults`, `derived_values`, `warnings`) and `ValidationErrorResponse` (`422` field path issues).
- [plan-outcomes.ts](file:///d:/Smart-itinerary/frontend/src/lib/fixtures/plan-outcomes.ts) — `draft` (including overnight `ActivityTiming`, `partial` images, `quality.warnings`, and `stages`), `clarification_required`, `infeasible`, and `persistence_failed` (`itinerary_id: null` with usable draft).
- [images.ts](file:///d:/Smart-itinerary/frontend/src/lib/fixtures/images.ts) — `found`, `missing`, and `unavailable` attraction image responses with full Wikimedia attribution/license metadata.
- [saved-trips.ts](file:///d:/Smart-itinerary/frontend/src/lib/fixtures/saved-trips.ts) — `SavedPage` and `SavedTrip` including `manual_gallery_ids`.

---

## 8. Security Architecture

Documented in [frontend-security-architecture.md](file:///d:/Smart-itinerary/docs/frontend-security-architecture.md) and typed in [bff-spec.ts](file:///d:/Smart-itinerary/frontend/src/server/bff-spec.ts):
- Loopback binding (`127.0.0.1`), `Host`/`Origin` validation, and custom-header CSRF protection on mutations.
- Server-only `ITINERARY_ACCESS_KEY`, restricted persistent server-side gallery credential vault across restarts (replacing an expanding cookie), session/ownership enforcement, and explicit upstream allowlist.
- Stripping incoming `forwarded` / `x-forwarded-for` headers, `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff` for image bytes, `300,000ms` configurable planning timeout, and secret/body redaction.

---

## 9. Browser Verification & Screenshots

Verified against the production Next.js server (`next start` on `http://127.0.0.1:3000`) via [showcase.spec.ts](file:///d:/Smart-itinerary/frontend/tests/e2e/showcase.spec.ts) in headless Chrome:
- **Viewports tested:** `390×844`, `768×1024`, `1280×800` (full page), `1440×900`, plus `prefers-reduced-motion: reduce` (`1280×800`).
- **Measured assertions passed:**
  - `scrollWidth <= innerWidth` (zero horizontal overflow at all 4 widths).
  - `body` background `rgb(247, 245, 239)` (`#F7F5EF`), `Playfair Display` on `h1` (`32px` mobile / `64px` desktop), `Inter` on `body`, and `Material Symbols Outlined` font loaded.
  - Zero console errors, zero page errors, zero `>= 400` HTTP responses.
  - Zero `@axe-core/playwright` accessibility violations across all 4 viewports.
  - `prefers-reduced-motion: reduce` sets `.animate-ken-burns` `animationName` to `none`.
- **Captured verification screenshots** (stored outside git in scratch directory):
  - `showcase-mobile-390.png`
  - `showcase-tablet-768.png`
  - `showcase-laptop-1280.png`
  - `showcase-desktop-1440.png`

---

## 10. Typecheck, Lint, Test & Build Results

All checks passed after the final edit:
- `npm run typecheck` (`tsc --noEmit`): **Passed (0 errors)**
- `npm run lint` (`eslint .`): **Passed (0 errors, 0 warnings)**
- `npm run test:unit` (`vitest run`): **Passed (8/8 tests in `tests/unit/foundation.test.ts`)**
- `npm run build` (`next build`): **Passed (static routes `/`, `/_not-found`, `/icon.svg`)**
- `npm run test:e2e` (`playwright test`): **Passed (5/5 tests in `tests/e2e/showcase.spec.ts`)**
- Backend immutability (`git status --short backend/`): **Clean (0 backend changes)**
- Secret hygiene scan across `frontend/src/app`, `frontend/src/components`, and `frontend/.next/static`: **0 secret matches**

---

## 11. Remaining Blockers

- **Stitch Screen HTML & Screenshot Exports:** Per Section 2, the 8 per-screen `.html` files (and `get_screen` JSON for screens 7 & 8) could not be fetched while Stitch MCP and Chrome DevTools remote debugging were unavailable. This blocks exact screen-markup reference in Phases F1.5–F1.9, **not** Phase F1.3 (BFF) or Phase F1.4 (design-system primitives, whose `manifestJson` HTML sticker sheets were fully retrieved).
- **Phase F1.4.1 Update:** All 8 screen HTML files were later manually supplied under `stitch-exports/screens/` and verified via isolated Chromium rendering in [phase-f1-4-1-report.md](file:///d:/Smart-itinerary/docs/phase-f1-4-1-report.md). Original Stitch screenshots and session-gated `lh3.googleusercontent.com/aida/...` sample photographs remain unavailable.

---

## 12. Readiness for Phase F1.3

**Ready to proceed to Phase F1.3 (Server-Side BFF & Persistent Gallery Credential Store).** All design tokens, directory boundaries, OpenAPI TypeScript contracts, mock fixtures, security specifications, and automated verification harnesses are in place and passing.
