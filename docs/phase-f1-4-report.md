# Phase F1.4 Report — Premium Design System Primitives and Cinematic Motion Foundation

**Date:** 2026-12-17  
**Scope:** Reusable Stitch design-system UI primitives, photography presentation system, GSAP & Motion cinematic animation architecture, shared-image transition primitive, development-only Component & Motion Laboratory, and multi-viewport verification.  
**Backend / BFF Impact:** None. FastAPI backend (`backend/`), PostgreSQL schemas, existing saved trips, encrypted gallery credential vault, and Phase F1.3 BFF routes remain unmodified.

---

## 1. Installed Dependencies and Versions

Added only compatible, stable dependencies justified by Phase F1.4 components, accessible primitives, and cinematic motion (`frontend/package.json` and `frontend/package-lock.json` preserved; `npm audit --audit-level=high` reported `0` vulnerabilities):

| Package | Version | Purpose |
| --- | --- | --- |
| `gsap` | `3.15.1` | Editorial scroll-triggered and timeline choreography (`ScrollTrigger`) |
| `@gsap/react` | `2.1.2` | Lifecycle-safe `useGSAP()` context cleanup on React StrictMode / unmount |
| `motion` | `15.0.3` | Interruptible layout transitions, gestures, `AnimatePresence`, and `<MotionConfig>` |
| `@base-ui/react` | `1.9.0` | Accessible headless Tabs, Dialog, AlertDialog, and Tooltip primitives |
| `sonner` | `2.0.8` | Non-blocking toast notification manager (`EditorialToaster`) |
| `clsx` | `2.1.1` | Conditional class composition |
| `tailwind-merge` | `3.7.3` | Custom token-aware utility merging (`extendTailwindMerge`) |
| `@testing-library/react` (dev) | `16.3.3` | Component and unmount cleanup unit testing |
| `jsdom` (dev) | `26.1.0` | DOM test environment for Vitest component tests |

**Preserved foundation packages:** `next@16.5.3`, `react@19.3.1`, `react-dom@19.3.1`, `material-symbols@0.51.0`, `tailwindcss@4.3.5`, `typescript@5.9.3`, `eslint@9.39.5`, `vitest@5.1.2`, `@playwright/test@1.66.0`, `@axe-core/playwright@4.14.1`.

**React ViewTransition compatibility check:** `react@19.3.1` exports `ViewTransition` (`symbol`) and `addTransitionType` (`function`). Rather than forcing experimental cross-document assumptions, `src/lib/motion/tokens.ts` provides `supportsNativeViewTransition()` and `supportsReactViewTransition()` runtime guards with clean CSS/Motion fallbacks.

---

## 2. Implemented Reusable Components

All primitives extend the existing `frontend/src/components/` foundation while preserving the approved **Smart Itinerary — The Cinematic Travel Journal** Stitch visual identity (Warm Ivory `#F7F5EF`, Deep Forest `#183E35`, Muted Sage `#B9C7AC`, Warm Clay `#CF9874`, Charcoal `#202522`, Playfair Display, Inter, Material Symbols Outlined, 26 colour tokens, 13 typography tokens, 6 radius tokens, 7 spacing tokens).

### UI Primitives
- **Buttons (`frontend/src/components/ui/button.tsx`):** `PrimaryButton`, `SecondaryButton`, `TextButton`, `DestructiveButton`, and `IconButton` supporting `loading`, `loadingLabel`, `disabled`, `aria-busy`, 44 px+ minimum touch targets, `:active` tactile press scaling, and clear focus rings.
- **Form Controls (`frontend/src/components/ui/input-field.tsx`, `frontend/src/components/ui/form-controls.tsx`):** `TextField` (with optional `maxLength` and `aria-live="polite"` counter), `TextAreaField` (supporting backend 4,000-char instruction ceiling), `SelectField`, `DateField`, `NumericStepper` (bounded `min`/`max`, `ArrowUp`/`ArrowDown` keyboard support, `tabular-nums`), `CheckboxField`, and `RadioGroup`. Inputs enforce a 16 px mobile floor to prevent iOS Safari zoom.
- **Chips & Provenance Badges (`frontend/src/components/ui/chips.tsx`):** `ActionChip`, `FilterChip`, `IconChip`, animated/keyboard-reorderable `DestinationChip` (move up/down + remove with `AnimatePresence`), and `ProvenanceBadge` covering `user-provided`, `default`, `derived`, `ai-decided`, `requested-attraction`, and `optional-discovery`.
- **Cards (`frontend/src/components/ui/card.tsx`):** Composable `Card`, `CardHeader`, `CardMedia`, `CardBody`, `CardFooter`, plus semantic variants `EditorialCard`, `DestinationPhotoCard`, `SelectablePreferenceCard`, `SavedTripCard`, `ActivityCard`, `WarningCard`, and `EmptyStateCard`.
- **Navigation Primitives (`frontend/src/components/ui/navigation.tsx`):** `EditorialTabs` (Base UI `Tabs` with `activateOnFocus` and animated `Tabs.Indicator`), `DayPills`, `WizardStepper`, `Breadcrumbs`, `PaginationControls`, and `NavigationDrawer` (Base UI `Dialog`).
- **Feedback Primitives (`frontend/src/components/ui/feedback.tsx`):** `EditorialToaster` (`sonner`), `editorialToast`, `InlineAlert`, `Skeleton`, `SkeletonCard`, `IndeterminateLoader` (without fabricated progress percentages), `ModalDialog`, `ConfirmationDialog` (Base UI `AlertDialog`), `ErrorState`, `EmptyState`, `EditorialTooltipProvider`, and `EditorialTooltip` (Base UI `Tooltip`).

### Development-Only Component & Motion Laboratory
- **Files:** `frontend/src/components/lab/component-motion-lab.tsx`, `frontend/src/components/lab/motion-lab-section.tsx`, and `frontend/src/app/page.tsx`.
- **Organization (10 sections):** (1) Typography and colour system, (2) Buttons and form controls, (3) Destination chips and preference cards, (4) Navigation and tabs, (5) Editorial cards, (6) Photograph components, (7) Gallery lightbox, (8) Dialogs and feedback, (9) Cinematic motion demonstrations (10 interactive demos: text entrance, image crossfade, image zoom, layered parallax, scroll reveal, animated card entrance, chip insertion/removal, shared-image gallery expansion, tab transition, dialog transition), and (10) Accessibility and reduced-motion examples.
- **Public-exposure guard:** `frontend/src/app/page.tsx` uses `force-dynamic`, `robots: { index: false, follow: false }`, and renders the lab only when `NODE_ENV !== "production" || process.env.SMART_ITINERARY_DEV_LAB === "1"`.

---

## 3. Component Architecture

- **Root provider wiring (`frontend/src/app/layout.tsx`):** Mounts `<MotionProvider>` (`reducedMotion="user"`), `<EditorialTooltipProvider>`, and a single `<EditorialToaster />`.
- **Custom Tailwind v4 merge configuration (`frontend/src/lib/cn.ts`):** Uses `extendTailwindMerge` registering the 13 Stitch `--text-*` scale tokens (`display-xl` through `label-sm`) under `font-size`. This prevents `tailwind-merge` from misclassifying size utilities like `text-label-md` as colour utilities and stripping `text-on-primary` (identified and verified with `@axe-core/playwright` contrast scanning).
- **Accessible semantics:**
  - `WarningCard` renders `<div role="status">` rather than landmark `<aside role="status">`.
  - `AttractionThumbnail` renders a non-interactive `<div>` when `onClick` is omitted so `DestinationPhotoCard` never nests `<button>` inside `<button>`.
  - Headless interactions (focus trap, Escape dismissal, focus restoration, roving tab focus) are delegated to `@base-ui/react`.

---

## 4. GSAP Animation Architecture

- **Module:** `frontend/src/lib/motion/gsap-choreography.ts` (`ensureGsapRegistered()` registers `ScrollTrigger` and `useGSAP`).
- **Implemented hooks:**
  - `useMaskedTextReveal`
  - `useEditorialStagger`
  - `useScrollReveal`
  - `useLayeredParallax`
  - `useKenBurns`
  - `useDirectionalImageMask`
  - `useCoordinatedTimeline`
- **Lifecycle & responsiveness:** Every hook wraps GSAP creation inside `useGSAP()` and `gsap.matchMedia()` so timelines and `ScrollTrigger` instances clean up on unmount (verified in unit tests) and honor `(prefers-reduced-motion: reduce)` and mobile breakpoints.
- **Property isolation:** GSAP exclusively animates dedicated ref/attribute targets (`[data-gsap-reveal]`, `[data-gsap-stagger]`, `[data-gsap-parallax]`, `useKenBurns`, `useDirectionalImageMask`, `useCoordinatedTimeline`). GSAP and Motion never animate the same property on the same element simultaneously.

---

## 5. Motion Animation Architecture

- **Tokens (`frontend/src/lib/motion/tokens.ts`):** Centralizes Stitch durations (`150ms`, `320ms`, `700ms`, `18000ms`), `MOTION_CURVES`, `SPRING_CONFIGS`, and environment checks (`prefersReducedMotion()`).
- **Primitives (`frontend/src/components/motion/motion-primitives.tsx`):**
  - `MotionProvider`: Global `<MotionConfig reducedMotion="user">`.
  - `MotionInteractiveCard`: Interruptible hover/tap spring interaction using composite properties (`transform`, `opacity`).
  - `MotionExpandable`: Smooth interruptible height/opacity disclosure.
- **Stateful UI integration:** `DestinationChip` insertion/removal (`AnimatePresence` + `layout`), `EditorialTabs` indicator transition, `NavigationDrawer` / `ModalDialog` entrances, and `GalleryLightbox` horizontal swipe gesture handling.

---

## 6. Shared-Image Transition Implementation

- **`SharedImageFrame` & `preloadImageUrl()` (`frontend/src/components/motion/motion-primitives.tsx`):**
  - Preloads incoming image URLs via an offscreen `Image` instance before swapping frames so transitions avoid white flashes, broken-image flashes, and sudden layout shifts.
  - Supports graceful load-error states and reduced-motion fallbacks.
  - Designed to support destination banner crossfades, attraction thumbnail expansions, gallery lightbox opens/closes, and future saved-trip-card-to-hero continuity transitions.

---

## 7. Photography Component Architecture

- **Offline local demo assets (`frontend/public/demo-photos/`):** `amber-fort-dawn.svg`, `fushimi-inari-gates.svg`, and `udaipur-pichola.svg` provide clean licensed local artwork with zero calls to Wikimedia or Wikipedia APIs.
- **Components (`frontend/src/components/photography/photo-primitives.tsx`, `frontend/src/components/photography/gallery-lightbox.tsx`):**
  - `PhotoRecord`, `isProtectedManualPhotoUrl`, `ImageSkeleton`, `MissingPhotoPlaceholder`, `PhotoCountOverlay`, `PhotoAttribution`, `DestinationHeroImage`, `EditorialPhotoCard`, `AttractionThumbnail`, `ResponsiveThumbnailGrid`, and `GalleryLightbox`.
  - Uses standard `<img>` elements deliberately so protected same-origin manual photographs (`/api/bff/manual/*`) bypass Next.js shared image optimization caches and respect `Cache-Control: private, no-store`.
  - Preserves Wikimedia/Wikipedia photographer attribution, licence badge + link, and source file-page link separately from manual traveller uploads.
  - `GalleryLightbox` implements keyboard navigation (`ArrowLeft`, `ArrowRight`, `Escape`), drag swipe gestures, thumbnail strip selection, `SharedImageFrame`, and `PhotoAttribution`.

---

## 8. Accessibility and Reduced-Motion Support

- **WCAG / ARIA validation:** Zero violations reported by `@axe-core/playwright` across the entire Component & Motion Laboratory.
- **Keyboard interactions verified:** Arrow-key tab activation (`activateOnFocus`), `NumericStepper` boundary enforcement and arrow keys, destination chip reordering and removal, modal focus trapping and restoration on `Escape`, and gallery lightbox arrow/Escape navigation.
- **Reduced motion:** Verified under Chromium emulation (`prefers-reduced-motion: reduce`). `<MotionConfig reducedMotion="user">` disables spring/layout travel and `gsap.matchMedia()` bypasses scroll/Ken Burns animations while keeping content immediately readable.

---

## 9. Browser Screenshots

Verified visually in real Chromium across desktop, tablet, and mobile breakpoints (`C:\Users\HP\.gemini\antigravity\brain\65ccc9a9-14da-455c-a31e-d33cbd26f170\scratch\screenshots\`):

| Viewport | Screenshot File | Visual Inspection Notes |
| --- | --- | --- |
| `360px` | `lab-mobile-360.png` | Single-column stacking, Warm Ivory `#F7F5EF` canvas, readable 16 px inputs, zero overflow |
| `390px` | `lab-mobile-390.png` | Clean mobile touch targets and photo card wrapping |
| `768px` | `lab-tablet-768.png` | Multi-column editorial card and photo attribution layout |
| `1280px` | `lab-laptop-1280.png` | Crisp Playfair Display + Inter hierarchy, Material icons, photo skeletons/placeholders |
| `1440px` | `lab-desktop-1440.png` | Full desktop grid symmetry, surface hierarchy, and contrast compliance |

*(Note: During Playwright `fullPage: true` captures taken after scrolling for interactive checks, Chromium renders the `sticky top-0` laboratory header at the active viewport position, which is standard CSS `position: sticky` behavior.)*

---

## 10. Performance Observations

- **Composite-only motion:** Interactive Motion and GSAP transitions target `transform` and `opacity`, avoiding layout thrashing during typing and routine interactions.
- **Bounded work:** No permanent `will-change` declarations or uncontrolled infinite animation loops are registered outside explicit bounded demos; offscreen `gsap` animations gate through `ScrollTrigger` and `matchMedia()`.
- **Preloaded shared transitions:** `preloadImageUrl()` prevents visual flicker when switching destination banners or opening gallery photos.
- **Static & dynamic build output:** `next build` completed cleanly with `0` warnings; protected/dynamic `/` lab route and all `14` `/api/bff/*` handlers compile cleanly without leaking credentials into client bundles (`0` matches in secret scan across `frontend/src/app`, `frontend/src/components`, and `frontend/.next/static` excluding `api`).

---

## 11. Test, Lint, Typecheck and Build Results

All verification checks ran and passed after the final Phase F1.4 edits:

| Check | Command | Result |
| --- | --- | --- |
| TypeScript | `npm run typecheck` (`tsc --noEmit`) | Passed (`0` errors) |
| ESLint | `npm run lint` (`eslint .`) | Passed (`0` errors, `0` warnings) |
| Unit & Component Tests | `npm run test:unit` (`vitest run`) | Passed (`4` files, `34` tests: `foundation.test.ts` 8, `bff-routes.test.ts` 7, `bff-security-vault.test.ts` 10, `components.test.tsx` 9) |
| Production Build | `npm run build` (`next build`) | Passed (`0` warnings; dynamic `/` + `/_not-found` + `/icon.svg` + `14` `/api/bff/*` routes) |
| Browser E2E & Accessibility | `npm run test:e2e` (`playwright test`) | Passed (`7/7` tests in `19.4s` across `360px`, `390px`, `768px`, `1280px`, `1440px`, interactive controls/tabs/dialogs/lightbox/toast, `prefers-reduced-motion: reduce`, live BFF CSRF `403`, `0` axe-core violations, `0` horizontal overflow, `0` console/page/HTTP errors) |
| Backend Immutability | `git status --short backend/` | Empty (`0` modified backend files) |

---

## 12. Remaining Stitch Asset Blockers

- **Blocked external exports:** Individual `.html` exports and per-screen definitions for the eight application screens remain unavailable via Stitch MCP recovery:
  1. Landing Page — Amber Fort Dawn
  2. Smart Trip Planner
  3. Travel Preferences
  4. Review Your Journey
  5. Crafting Your Journey
  6. Generated Itinerary Results
  7. Attractions & Photo Galleries
  8. My Trips — Travel Journal
- **Honest scope statement:** Full-screen Stitch visual parity cannot yet be claimed for those eight pages until their exports or approved screen specifications are supplied. Component-level visual parity is anchored against the retrieved Stitch `DESIGN.md`, `tokens.json`, and six canonical component HTML sticker sheets (`button.html`, `input-field.html`, `card.html`, `chip.html`, `modal.html`, `tabs.html`).
- **Phase F1.4.1 Update:** All 8 manual screen HTML exports were supplied under `stitch-exports/screens/` and audited against the backend contract (including removing the `Images per attraction` preference slider and generating local Chromium reference screenshots in `stitch-exports/reference-screenshots/`; see [phase-f1-4-1-report.md](file:///d:/Smart-itinerary/docs/phase-f1-4-1-report.md)). Original Stitch screenshots and session-gated `lh3.googleusercontent.com/aida/...` image assets remain unavailable.

---

## 13. Readiness for Phase F1.5 & Recorded Integration Verification Items

The design system, component primitives, photography system, animation architecture, generated API contracts, and secure BFF foundation are ready for application page implementation once Phase F1.5 begins.

### Integration Verification Items Recorded for Later End-to-End Testing
Per Phase F1.4 requirements, the following items are carried forward verbatim for end-to-end BFF/backend verification in subsequent integration phases:

1. **Gallery accessibility after browser session loss:** Verify re-accessing owner-scoped encrypted gallery vault entries across browser restarts / cleared session cookies when reusing the persistent server-side credential store.
2. **Stable, cryptographically random gallery secret configuration:** Verify deployment/runtime guidance and startup checks enforce stable, high-entropy vault encryption keys (`ITINERARY_GALLERY_VAULT_SECRET` / configured local secret) rather than ephemeral or weak defaults.
3. **Compatibility of BFF body limits with upstream FastAPI limits:** Verify BFF request size limits (`256 KiB` JSON body cap; `5 MiB` photograph upload plus `512 KiB` multipart overhead) align identically with FastAPI/Pydantic validation ceilings without premature proxy truncation or unhandled `413` responses.
4. **Actual end-to-end timeout behaviour:** Verify the configured `300,000 ms` (`300s`) planning timeout against live long-running Gemini itinerary generation and confirm client guidance when outcomes remain uncertain in saved trip history.
