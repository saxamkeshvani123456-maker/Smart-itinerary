# Phase F1.9 — Photo management and My Trips

The approved F1.8 checkpoint is `d7a517f76229af7e2413252a38457e13d29d759b`. The staged inventory contained 20 source, test and report files. The credential and signed URL scan found no candidates.

## Routes and visual references

Attractions & Photos remains the `photos` tab of the itinerary journal. Saved and current itineraries share the gallery presentation and its supported actions. The illustrative sample remains read-only. `/trips` is the full saved travel journal. `/trips/check` still provides the smaller recovery view used by generation.

Stitch Screen 7 guided the requested and discovered gallery groups, two- and three-column cards, editorial cover frames, action placement and upload dialog. Screen 8 guided the My Trips cover cards, empty and unavailable states, and Load More action. Mock state-switcher controls were omitted. The original unavailable photographs were left in the reference files. The running UI uses photos returned for the actual trip, with a neutral fallback for missing covers.

## Automatic retry and manual photography

Retry Photo Search runs the existing `POST /api/bff/itineraries/images` for the **whole itinerary** after a user action. The request uses the exact itinerary and includes its ID when saved. The BFF applies the centralized maximum of eight automatic photos per attraction. Every returned destination is reconciled by its destination ID. Successful additions are deduplicated, while previously usable photographs survive incomplete searches. The app shows the actual number returned. Unsaved automatic updates are temporary. Browsing the page or receiving fewer than eight photos does not start a search.

A traveller selects or drops a JPEG, PNG or WebP file up to 5 MiB. The dialog shows a local preview, filename and size. Upload starts on confirmation. Temporary object URLs are revoked when replaced or dismissed. For a saved trip, the workflow checks the current linked gallery before creating a new one. It creates a gallery with the exact itinerary and destination ID only when needed, stores the returned non-secret gallery ID, links it to the saved itinerary, then sends the multipart `photograph` field. A recoverable association or upload failure retains the gallery ID for the next attempt. An uncertain creation is blocked from automatic recreation. An uncertain upload requires gallery recovery before another upload.

Manual deletion uses the selected gallery and image UUIDs and requires confirmation and HTTP 204. The contact sheet, timeline, hero and lightbox share the current photo data. Successful deletion removes the selected manual photograph from the view and restores focus to its attraction. Automatic images have no deletion action. Lightbox expansion, keyboard and touch navigation, count and attribution use the existing photography primitives.

## Credential and recovery boundaries

The client calls the existing same-origin BFF routes with the required `x-requested-with: SmartItinerary` header on mutations. The BFF validates Host, Origin and UUIDs and forwards only allowlisted endpoints. It obtains the trip key server-side and stores gallery access keys in the encrypted vault, bound to the owner and signed HttpOnly `si_session` cookie. The browser only receives gallery and image IDs. Protected file and thumbnail requests go directly to same-origin BFF routes with private no-store delivery, outside Next’s public image optimizer.

Within a tab, confirmed upload and delete responses update known manual image IDs without requesting automatic enrichment. Session storage recovers only those non-secret IDs and operation markers. Saved detail exposes gallery associations and stored automatic photos, with no standalone read endpoint for the contents of a manual gallery. Loading other photos from a linked gallery uses the backend’s combined gallery composition and image search as an explicit action. It can contact Wikimedia and still refreshes the whole itinerary. The gallery shows when its locally known list may be incomplete. Ordinary navigation, upload and deletion do not call the combined endpoint.

A gallery created outside the BFF, a lost session cookie, or a missing vault entry can leave the gallery ID visible while its photos remain inaccessible. The frontend cannot reconstruct the key and does not replace the gallery. A vault failure after upstream creation can leave an unconfirmed standalone gallery without a returned ID. There is no supported client action to list or recover that orphan. Saved-trip association requires the existing PostgreSQL manual image store.

Both the BFF and FastAPI cap full itinerary image-search and gallery-creation JSON bodies at 2 MiB. The BFF and FastAPI limit the file itself to 5 MiB. The existing multipart envelope differs: the BFF permits an extra 512 KiB, and the upstream permits an extra 64 KiB. The BFF rewrites the request as a single `photograph` part with a fixed filename to keep overhead small. The upstream still has final authority over size, signature and image validation. Saved gallery association has a 4 KiB JSON cap.

Server configuration uses `SMART_ITINERARY_BACKEND_URL`, `ITINERARY_ACCESS_KEY`, `BFF_GALLERY_SECRET`, `BFF_GALLERY_VAULT_PATH`, `BFF_ALLOWED_ORIGINS`, `BFF_PLAN_TIMEOUT_MS`, `BFF_GENERATE_TIMEOUT_MS`, `BFF_IMAGE_TIMEOUT_MS`, `BFF_CRUD_TIMEOUT_MS`, `BFF_STATUS_TIMEOUT_MS` and `BFF_HYDRATION_CONCURRENCY`. History hydration defaults to four workers and remains bounded.

## My Trips

The journal loads nine cards at a time with `hydrate=true`, then follows the returned `next_offset`. The existing owner-scoped detail cache deduplicates reads and supplies actual destinations, duration, traveller count and stored cover photos. A failed detail read leaves a usable summary card. Empty history, first load, failed pages and authorization failures have their own UI. Retries repeat the corresponding history page request. Authorization failure clears the previously displayed cards.

Saved deletion confirms the exact journey and explains that independently stored manual photos remain. Confirmed deletion removes the card, invalidates the saved detail, refreshes pagination from the first page and clears matching local result and submission references. Photo search, manual mutations and associations also invalidate affected private hydration entries. Invalidated in-flight detail requests cannot repopulate the cache.

Use as starting point fetches the original requirements, preserves applicable preferences and distinguishes omitted values from defaults. Replacing a meaningful draft requires confirmation. The action starts a new planner draft and makes no generation request.

## Motion, accessibility and screenshots

Cards and gallery updates use Motion with reduced-motion handling. The existing lightbox and journal hero retain their transitions. The cover selects a real available photo and uses the existing frame across surfaces. Navigation does not wait for a decorative card-to-banner transition. Dialogs trap focus and Escape dismisses the lightbox. The upload dialog supports the keyboard file picker as well as drops. Browser checks cover 360, 390, 768, 1280, 1440 and 1920 pixels.

Playwright captures are under `frontend/test-results/f19/`:

- `attraction-photos-1440.png`, `attraction-photos-390-reduced.png`, `missing-photo-1440.png`
- `single-photo-lightbox.png`, `multiple-photo-lightbox.png`
- `manual-upload.png`, `successful-upload.png`, `delete-photograph-confirmation.png`
- `my-trips-1440.png`, `my-trips-390.png`, `history-empty.png`, `history-unavailable.png`, `delete-trip-confirmation.png`

## Remaining integration and F1.10

Test automation used mocked data and local image responses. The live checks still needed are the PostgreSQL-backed gallery association and protected read with a real vault session, history pagination against saved fixtures, and an explicitly authorized combined image search. Exercise these with disposable local data. FastAPI, PostgreSQL schemas, the original Stitch exports and real saved trips were preserved. F1.10 can audit the cookie-loss limitation and the absence of a standalone gallery metadata read.

Additional Playwright MCP captures are `mcp-trips-1440.png` and `mcp-upload-390.png` in the same folder. They inspect the desktop history and mobile upload dialog using synthetic saved-trip responses.

## Verification results

- Typecheck, ESLint and the production build passed on the final implementation.
- Vitest passed all 65 cases, including the 59-case F1.8 baseline.
- The complete Playwright suite passed all 69 cases together on the final production build at isolated port 3016. It includes the 54-case F1.8 baseline and 15 gallery and history cases.
- Playwright MCP confirmed the desktop history and the reduced-motion mobile upload dialog. Desktop and mobile accessibility scans passed after making the lightbox header and footer local dialog elements instead of duplicate page landmarks.
- Git diff checks passed. All verification used synthetic data and mocked provider responses.
