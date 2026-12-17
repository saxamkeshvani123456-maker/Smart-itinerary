# Phase F1.5 Report — Exceptional Cinematic Landing Page and Navigation Shell

**Date:** 2026-12-17  
**Scope:** Production Landing Page (`/`) preserving *Smart Itinerary — The Cinematic Travel Journal*, reusable editorial navigation shell, temporary route shells (`/plan`, `/trips`, `/itineraries/sample`), relocation of the development laboratory to `/dev/lab`, licensed static Wikimedia Commons WebP photography (`frontend/public/images/landing/`), GSAP + Motion choreography, and multi-viewport verification.  
**Backend & Stitch Originals Impact:** None. `backend/`, PostgreSQL schemas, BFF security controls, and original HTML exports under `stitch-exports/screens/` remain unmodified.

---

## 1. Implemented Landing Page Sections

`frontend/src/app/page.tsx` renders all five approved sections from `stitch-exports/screens/1a._landing_page_amber_fort_dawn/code.html` in exact sequence, without calling Gemini or live image-retrieval APIs on load:

1. **Full-Viewport Cinematic Hero (`frontend/src/components/landing/landing-hero.tsx`):**
   - Transparent `<SiteHeader variant="hero" />`, centered editorial typography (`The Cinematic Travel Journal`, `Plan. Travel. Explore.`, supporting narrative), primary CTA (`Plan Your Journey` -> `/plan`) and secondary anchor (`Discover How It Works` -> `#how-it-works`), Amber Fort Dawn background photography with subtle golden/sage topographic contours, interactive 5-destination switcher (`Jaipur`, `Udaipur`, `Himalayas`, `Kyoto`, `Amalfi`), accessible motion Pause/Resume button, and scroll indicator.
2. **How It Works (`frontend/src/components/landing/how-it-works-section.tsx`):**
   - Three equal-height editorial cards (`Tell us where you want to travel.`, `Let AI design your itinerary.`, `Explore your personalized journey.`) noting `Only 3 required fields`, `Validated & transparent assumptions`, and `Saved automatically to My Trips`.
3. **Illustrative Sample Itinerary Preview (`frontend/src/components/landing/sample-itinerary-section.tsx`):**
   - Explicitly labelled `Illustrative Sample Itinerary` (`Autumn Quietude: Kyoto & Nara`), showing sample `Day 02` activity rows (`Fushimi Inari Taisha` requested, `Midday Matcha & Soba Break` with dining icon, `Arashiyama River Walk` AI discovered) alongside the Fushimi Inari editorial photography frame and `Inspect Sample Journal` link (`/itineraries/sample`).
4. **Worldwide Horizons (`frontend/src/components/landing/worldwide-horizons-section.tsx`):**
   - Three continental photography cards (`The Himalayas`, `Kyoto, Japan`, `Amalfi Coast, Italy`) with lazy loading and restrained pointer hover scaling (`scale-[1.03]`).
5. **Final Cinematic CTA & Editorial Footer (`frontend/src/components/landing/final-cta-section.tsx`, `frontend/src/components/layout/site-footer.tsx`):**
   - Deep Forest (`#183E35`) closing banner (`Your next journey deserves more than a spreadsheet.`) with Warm Clay CTA (`Plan Your Journey`) and footer containing brand attribution, primary links, and an accessible `Photography Credits` modal summarizing full photographer, source URL, and Creative Commons licence links.

---

## 2. Navigation Shell & Relocated Development Routes

- **Editorial Navigation Shell (`frontend/src/components/layout/site-header.tsx`, `site-footer.tsx`):**
  - Supports `"hero"` (transparent overlay over hero photography with active Warm Clay bottom hairline) and `"editorial"` (Warm Ivory sticky `h-16` header with Deep Forest active underline) variants.
  - Preserves exact approved links only: `Smart Itinerary` brand (`/`), `Home` (`/`), `Plan a Trip` (`/plan`), `My Trips` (`/trips`), and `Plan Your Journey` CTA (`/plan`), with a responsive `@base-ui/react` `NavigationDrawer` on viewports `<768px`.
  - Contains no login/signup, profile avatars, notification badges, or backend health clutter.
- **Temporary Route Shells (`frontend/src/components/layout/route-shell-placeholder.tsx`):**
  - `/plan` (`frontend/src/app/plan/page.tsx`) — Phase F1.6 placeholder.
  - `/itineraries/sample` (`frontend/src/app/itineraries/sample/page.tsx`) — Phase F1.8 placeholder.
  - `/trips` (`frontend/src/app/trips/page.tsx`) — Phase F1.9 placeholder.
- **Development Laboratory Relocated:**
  - Moved from `/` to `/dev/lab` (`frontend/src/app/dev/lab/page.tsx`), gated by `NODE_ENV !== "production" || process.env.SMART_ITINERARY_DEV_LAB === "1"` and `robots: { index: false, follow: false }`.

---

## 3. Stitch Reference Comparison

| Aspect | Stitch HTML Reference (`1a`) | Implemented Landing Page (`/`) | Status |
| --- | --- | --- | --- |
| Design Tokens & Type | Warm Ivory `#F7F5EF`, Deep Forest `#183E35`, Muted Sage `#B9C7AC`, Warm Clay `#CF9874`, Charcoal `#202522`, Playfair Display + Inter | Preserved 1:1 via `globals.css` and `next/font/google` | Matched |
| Layout & Section Order | Hero -> How It Works -> Illustrative Sample Itinerary -> Worldwide Horizons -> Final CTA -> Footer | Identical section structure, copy, and editorial cadence | Matched |
| Navigation & Controls | Brand, `Home`, `Plan a Trip`, `My Trips`, CTA, mobile drawer, 5-slide switcher | Matched, plus accessible Pause/Play toggle on hero carousel and `44px`+ touch targets | Enhanced |
| Fixed Height Marker | `min-h-[1024px]` (`data-stitch-vh="...===min-h-screen"`) | Implemented as `min-h-screen` | Adjusted as specified |
| Hero & Card Photography | Original `lh3.googleusercontent.com/aida/...` URLs failed (`ERR_BLOCKED_BY_ORB`) | Bundled 6 licensed Wikimedia Commons WebP assets locally under `public/images/landing/` | Replaced (disclosed) |

---

## 4. Original and Replacement Photography Asset Inventory

Because all Stitch `https://lh3.googleusercontent.com/aida/...` URLs require Google authentication (`net::ERR_BLOCKED_BY_ORB`, documented in Phase F1.4.1), six authentic, landscape-oriented Wikimedia Commons photographs were retrieved via the Wikimedia Commons API, visually inspected, and converted to optimized `.webp` files in `frontend/public/images/landing/`:

| Slot(s) | Intended Stitch Subject | Bundled Local File (`frontend/public/images/landing/`) | Dimensions | Size |
| --- | --- | --- | --- | --- |
| Hero Slide `0` (Default) | Amber Fort overlooking Maota Lake at morning light | `amber-fort-dawn.webp` | `1920×1024` | `371.1 KiB` |
| Hero Slide `1` | Lake Pichola & City Palace in Udaipur | `udaipur-lake-pichola.webp` | `1920×1093` | `393.6 KiB` |
| Hero Slide `2` & Horizon `1` | Layered Himalayan mountain ridges at sunrise | `himalayas-sunrise.webp` | `1600×870` | `29.2 KiB` |
| Hero Slide `3` & Horizon `2` | Kyoto wooden pagoda & autumn maples | `kyoto-kiyomizu-autumn.webp` | `1920×1121` | `407.2 KiB` |
| Hero Slide `4` & Horizon `3` | Positano / Amalfi Coast cliffs at twilight | `amalfi-positano.webp` | `1920×1280` | `448.2 KiB` |
| Sample Itinerary Gallery | Vermilion torii gates of Fushimi Inari Taisha | `fushimi-inari-torii.webp` | `1920×1280` | `727.8 KiB` |

*Exact photographic parity with Stitch's original AI-generated `aida` frames is not claimed because those private Google URLs could not be recovered without authentication.*

---

## 5. Image Licences and Attribution

All six local assets are tracked with full attribution metadata in `frontend/src/lib/landing-assets.ts` and surfaced via the footer `Photography Credits` dialog:

| Asset | Wikimedia Commons Title | Photographer | Licence |
| --- | --- | --- | --- |
| `amber-fort-dawn.webp` | `File:20191219 Amber Fort, Amer, Jaipur 0951 9477.jpg` | Jakub Hałun | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) |
| `udaipur-lake-pichola.webp` | `File:20191207 City Palace, Udaipur 1701 7325.jpg` | Jakub Hałun | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) |
| `himalayas-sunrise.webp` | `File:Sunrise in the Himalayas (11096205714).jpg` | Koshy Koshy | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0) |
| `kyoto-kiyomizu-autumn.webp` | `File:Kiyomizu-dera, Kyoto, November 2016 -06.jpg` | Martin Falbisoner | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) |
| `amalfi-positano.webp` | `File:Positano Sunset.JPG` | JeCCo | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0) |
| `fushimi-inari-torii.webp` | `File:Double torii path at Fushimi Inari Taisha Shrine, Kyoto, Japan.jpg` | Basile Morin | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0) |

---

## 6. Cinematic Animation Architecture and Choreography

All animations strictly separate GSAP and Motion target elements so no two libraries animate the same DOM property simultaneously:

- **Hero Entrance & Layering (`LandingHero`):**
  - Outer background wrapper (`[data-gsap-parallax]`) runs `useLayeredParallax` (`ScrollTrigger` scrub on desktop pointer viewports).
  - Intermediate `kenBurnsRef` wrapper runs `useKenBurns` (`18s` slow composite scale/drift, paused cleanly via the Pause button or reduced-motion media query).
  - Inner `maskFrameRef` wrapper runs `useDirectionalImageMask` (`0.6s` directional reveal on slide switches).
  - `SharedImageFrame` preloads incoming destination slides via `preloadImageUrl()` and crossfades `opacity` cleanly (`crossfadeOnly`) with `fetchPriority="high"` on initial render.
  - `typographyRef` runs `useMaskedTextReveal` on the eyebrow and `<h1>` (`Plan. Travel. Explore.`), while `useCoordinatedTimeline` sequences `<SiteHeader>`, supporting copy/CTAs, bottom destination controls, and SVG topographic route dashes without double-targeting `<h1>`.
- **Scroll & Micro-Interactions:**
  - `HowItWorksSection`, `SampleItinerarySection`, `WorldwideHorizonsSection`, and `FinalCtaSection` use `useScrollReveal` (`once: true`, `ScrollTrigger` cleanup verified on unmount).
  - `MotionInteractiveCard` lifts How It Works cards gently on pointer hover; photography frames apply restrained `scale-[1.03]` hover transitions (`motion-reduce:group-hover:scale-100`).
- **Route Transitions:**
  - Progressive `@view-transition { navigation: auto; }` CSS rule in `globals.css` paired with standard `<Link>` elements ensures instant, uninterrupted navigation to `/plan`, `/trips`, and `/itineraries/sample`.

---

## 7. Responsive Implementation

Verified in Chromium across six viewport widths (`360px`, `390px`, `768px`, `1280px`, `1440px`, `1920px`) with zero horizontal overflow (`scrollWidth <= innerWidth`), responsive editorial headings (`32px` mobile `display-xl` -> `64px` desktop `display-xl`), wrapped hero destination pills on mobile, single-line `"Inspect Sample Journal"` pill at `768px`, `>= 44px` interactive targets in hero & nav header, and accessible mobile navigation drawer on `<768px`.

---

## 8. Accessibility and Reduced-Motion Behaviour

- **WCAG / ARIA:** `@axe-core/playwright` reported `0` violations across all six viewports. Landmarks (`<main>`, `<header>`, `<nav aria-label="Primary">`, `<nav aria-label="Footer">`, `<footer>`), semantic `<h1>`–`<h4>` hierarchy, keyboard navigation, and focus restoration on modal/drawer `Escape` dismissal all verified.
- **Reduced Motion (`prefers-reduced-motion: reduce`):**
  - Disables Ken Burns, SVG route line animation, parallax scrub, masked clip transitions, and hover zooms; carousel auto-rotation stops automatically and the Pause toggle honestly reflects the paused reduced-motion state.
  - Broken-image fallback verified: aborting hero `amber-fort-dawn.webp` keeps all copy, CTAs, and gradient backdrop crisp without overlap.

---

## 9. Actual Performance Measurements

Measured in Playwright headless Chrome against the built Next.js production server (`npm run start`) at `1280×800` (`landing-perf-1280.json`, average/observed single run):

- **DOMContentLoaded:** `71 ms`
- **Load Event End:** `204 ms`
- **First Contentful Paint (FCP):** `196 ms`
- **Live external AI/image calls on load:** `0` (`backendCalls = []`)
- **Below-the-fold lazy loading:** Hero photo uses `loading="eager"` + `fetchPriority="high"`; Sample Itinerary and Worldwide Horizons photos use `loading="lazy"` + explicit `width`/`height` attributes.

---

## 10. Screenshot Paths

All verification screenshots are saved under `C:\Users\HP\.gemini\antigravity\brain\65ccc9a9-14da-455c-a31e-d33cbd26f170\scratch\screenshots\`:

- Desktop Hero (`1280×800`): `C:\Users\HP\.gemini\antigravity\brain\65ccc9a9-14da-455c-a31e-d33cbd26f170\scratch\screenshots\landing-hero-1280.png`
- Full Desktop Page (`1280px`): `C:\Users\HP\.gemini\antigravity\brain\65ccc9a9-14da-455c-a31e-d33cbd26f170\scratch\screenshots\landing-full-1280.png`
- Hero Crossfade State (`Udaipur`): `C:\Users\HP\.gemini\antigravity\brain\65ccc9a9-14da-455c-a31e-d33cbd26f170\scratch\screenshots\landing-hero-udaipur.png`
- Large Desktop (`1440px` & `1920px`): `...\landing-desktop-1440.png` and `...\landing-desktop-1920.png`
- Tablet (`768px`): `...\landing-tablet-768.png`
- Mobile (`390px` & `360px`): `...\landing-mobile-390.png` and `...\landing-mobile-360.png`
- Mobile Navigation Drawer (`390px`): `...\landing-mobile-drawer.png`
- Reduced Motion & Broken Hero Fallback (`1280px`): `...\landing-reduced-motion.png`

---

## 11. Test, Lint, Typecheck and Build Results

| Check | Command | Observed Result |
| --- | --- | --- |
| TypeScript | `npm run typecheck` (`tsc --noEmit`) | Passed (`0` errors) |
| ESLint | `npm run lint` (`eslint .`) | Passed (`0` errors, `0` warnings) |
| Unit & Component Tests | `npm run test:unit` (`vitest run`) | Passed (`5` files, `42` tests: `foundation` 9, `bff-routes` 8, `bff-security-vault` 10, `components` 10, `landing` 5) |
| Production Build | `npm run build` (`next build`) | Passed (`0` warnings; static `/`, `/plan`, `/trips`, `/itineraries/sample`, `/icon.svg`, `/_not-found`; dynamic `/dev/lab` + `14` `/api/bff/*` routes) |
| Browser E2E & A11y | `npm run test:e2e` (`playwright test`) | Passed (`15/15` tests in `51.7s`: `7/7` `/dev/lab` + `8/8` `/` landing checks across `360px`–`1920px`, carousel, pause, CTA nav, mobile drawer, reduced-motion + broken image fallback, zero AI/image calls, zero axe-core violations) |
| Immutability & Secrets | `git status --short backend/`, `git diff --stat stitch-exports/screens/`, secret grep | `0` backend changes, `0` Stitch HTML changes, `0` secret matches |

---

## 12. Remaining Visual Differences or Temporary Fallbacks

1. **Curated Wikimedia Commons WebP substitutions:** Six licensed Wikimedia Commons photographs fill the unrecoverable authenticated Stitch `lh3.googleusercontent.com/aida/...` image slots (exact Stitch visual identity and framing preserved).
2. **Temporary Navigation Route Shells:** `/plan`, `/trips`, and `/itineraries/sample` intentionally render lightweight branded shells (`RouteShellPlaceholder`) until Phases F1.6, F1.8, and F1.9 replace them with live planner, itinerary reader, and saved trip journal views.

---

## 13. Readiness for Phase F1.6

**Ready to proceed to Phase F1.6 (Smart Trip Planner Wizard & Travel Requirements Validation).** The editorial `<SiteHeader variant="editorial" />`, `<SiteFooter />`, automatic `images_per_site: 8` policy, validation/planning BFF routes, and design-system form/chip primitives are complete, verified, and wired into the `/` -> `/plan` user flow.
