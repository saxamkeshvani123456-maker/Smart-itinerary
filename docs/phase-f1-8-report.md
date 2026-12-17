# Phase F1.8 — Generated itinerary journal

F1.7 was checkpointed locally as `a807668506119abb8485ee3f1553913b6d7f9315`. Its 15 staged source, test and report files matched the approved inventory. The staged scan found no credential or signed URL candidates.

## Routes and Stitch comparison

| Route | Source and status |
| --- | --- |
| `/itineraries/[id]` | Reads the selected saved itinerary from the owner-scoped BFF. Shows Saved to My Trips after the detail read confirms the ID. |
| `/itineraries/current` | Opens the full result kept by the F1.7 planning store. Unsaved and persistence-failed drafts have distinct notices. |
| `/itineraries/sample` | A four-day illustrative Kyoto and Nara itinerary with existing licensed Fushimi Inari and Kiyomizu-dera photography. |

Stitch Screen 6 and its desktop, tablet and mobile captures guided the photographic banner, Warm Ivory surface, Deep Forest labels, Playfair headlines, tab bar, ordered route cards, sticky day rail and editorial activity rows. The prototype outcome switcher was omitted. The original image URLs did not render in the reference captures. The sample uses licensed bundled photographs of the places shown. Generated results use photographs from their own itinerary response.

## Shared model and overview

The typed journal adapter separates saved detail data from the initial planning response. It keeps normalized requirements, the itinerary, photo and private gallery references, warnings and the metadata available from each source. Final stage timings are shown only when the planning response supplied them. Saved detail data takes precedence for itinerary content and photographs.

The overview gives the duration, travellers, trip type, dates, overnight count and endpoints when the backend supplies them. It uses the ordered region labels for the journey sequence. The sequence is editorial rather than geographic. There are no map or routing calls. The date display formats calendar strings without moving them into the viewer’s timezone.

## Hero, schedule and photography

The hero selects a photograph from a matched attraction in the actual itinerary. It tries another returned photograph after a file failure and has a neutral illustrated fallback. The switcher preloads a selected photo. The SharedImageFrame crossfades it and syncs the caption to the displayed source. The banner includes its destination, credit, licence and source when provided.

The day rail is sticky on desktop and scrollable horizontally on mobile. A selected day shows its chronological schedule, local time estimates, day and UTC offsets for overnight or zone-changing activities, duration, transport, overnight suggestions and warnings. Day selection and result tabs survive refresh through compact URL values. Keyboard navigation and reduced motion are supported.

Timeline photography requires a sightseeing activity with a matching attraction ID. The attraction gallery uses the returned photo count and availability, avoids duplicates and provides a keyboard-operable lightbox. Every image in the lightbox retains its original attribution and licence. Other activity rows use Material Symbols. Manual images are accepted only on protected same-origin BFF file or thumbnail routes. Image management and retries remain for F1.9.

## Travel, transparency and recovery

Travel & Stay presents the returned modes, transfers, suggested areas, stay preferences and requirements. Planning transparency puts assumptions, validation findings, quality warnings, data limitations and request references together. Schedules and availability remain estimates and suggestions.

Confirmed missing and unauthorized saved records display recovery guidance without showing an earlier draft. A temporary failure can offer a clearly labelled earlier draft without photographs when the F1.7 planning response is available. The current route uses the in-memory draft if browser storage cannot be written. A missing current draft offers links back to review and recent saved trips. Result browsing never launches a planning request or an additional photo search.

## Motion, responsive layout and captures

GSAP handles the masked title treatment and desktop image parallax on the hero wrapper. Motion handles photo crossfades, section and day entrances and lightbox interaction. The reveal leaves the text readable and context cleanup removes the hero scroll effects. Browser checks exercise 360, 390, 768, 1280, 1440 and 1920 pixel layouts. The 390px capture uses reduced motion.

The Playwright captures are under `frontend/test-results/f18/`:

- `hero-1440.png` and `overview-1440.png` for the banner and full overview.
- `timeline-1440.png`, `photos-1440.png` and `travel-stay-1440.png` for the journal sections.
- `lightbox-1440.png` for the photo viewer.
- `overview-390.png`, `timeline-390.png`, `photos-390.png` and `travel-stay-390.png` for the mobile reduced-motion layout.
- `unsaved-no-photo-1280.png` for the fallback banner and saving-unconfirmed notice.
- `mcp-timeline-1440.png` and `mcp-photos-390.png` for the Playwright MCP inspection.

## Remaining integration and F1.9 readiness

The automated saved and current cases use mocked BFF responses and locally fulfilled image requests. A live saved-detail read with an authorized manual gallery and real returned photo URLs remains to be checked after review. The attraction gallery boundary and intact manual gallery references are ready for F1.9’s authorized management actions. The backend, BFF security, original Stitch exports and saved records were preserved.

## Verification results

- Typecheck, ESLint and the production build passed on the final implementation.
- Vitest passed 59 tests, including all 54 F1.7 baseline cases.
- The full Playwright run on isolated port 3016 passed all 41 existing cases and 10 of the first 12 new journal cases. The other two cases exposed accessible-name mismatches in the transparency and photo controls. After refining those controls and adding missing-current recovery coverage, all 13 journal cases and all seven shared-component laboratory cases passed on the final build.
- Playwright MCP inspected the desktop timeline and mobile attraction gallery. The final Playwright captures include the refined photo contact sheet and lightbox.
