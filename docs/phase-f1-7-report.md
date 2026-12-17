# Phase F1.7 — Journey generation and recovery

## Routes

| Route | Purpose |
| --- | --- |
| `/plan/generating` | Indeterminate planning, clarification, infeasibility, saving unconfirmed and request recovery |
| `/itineraries/[id]` | Retrieve the saved itinerary through the BFF and show a compact day outline |
| `/itineraries/current` | Open the available same-tab draft without requiring a saved ID |
| `/trips/check` | Read the ten latest saved trips during recovery, with a link to each saved itinerary |

F1.6 was checkpointed first as `03ca0000e09f70fa2a809e13f3e3274e77d46c29`. The 17 staged files matched the F1.6 inventory and the staged credential and signed URL scan found no candidates. The baseline had passed 48 unit tests and 25 browser tests.

## Stitch reference and motion

The original screen 5 HTML and desktop, tablet and mobile reference captures guided the Warm Ivory canvas, mountain silhouettes, dashed route lines, centered Playfair headline, clay compass rings and forest progress bar. The concentric rings explicitly use `fill="none"` to correct the solid black compass face visible in the Stitch captures. The shared navigation and footer frame the composition.

A scoped GSAP timeline overlaps the compass entrance, ring reveals, headline mask and supporting copy. The needle uses a gentle oscillation. The progress track uses a CSS sweep. Both ambient effects pause when the document is hidden, and teardown reverts the GSAP context, removes the visibility listener and unmounts the progress track. Reduced motion uses the static compass and track. Recovery and result entrances use Motion. The status remains readable as the animation settles and results open as soon as they arrive.

The backend supplies no live milestones or countdown. The screen displays an indeterminate progress bar and describes the request as in progress. Travellers are told that leaving the screen may still allow the request to complete and save.

## Submission and recovery

The validated review represents the ready state. An explicit Generate action uses the F1.6 typed handoff to send `POST /api/bff/itineraries/plan` with the original requirements, the same-origin request header and the logical `Idempotency-Key`. The server normalizes that original input. The handoff keeps the validated snapshot for the client, and the automatic request builder and BFF enforce eight images per attraction. Partial and unavailable photography remain usable outcomes.

The planning store tracks submission and in-progress states independently of the route. It distinguishes confirmed saved drafts, usable unsaved drafts, clarification, infeasibility, persistence failure, uncertain completion, known request errors and missing submissions. Its browser request starts in the review action. StrictMode effects and remounts read state without starting a request. A return to review shows a link to the existing planning status. Material payload edits create a new submission identity. Before posting, the store records the logical key and first attempt time in same-tab session storage. The original draft remains in the existing planner recovery store.

A refresh with an unresolved request opens the uncertain state. Browser disconnection and HTTP 504 also use that state. The frontend lets the BFF enforce its configured timeout, 300 seconds by default. Recovery offers a read-only check of recent trips and asks for explicit confirmation before an eligible retry. Retries within the conservative 15-minute window reuse the original key and payload. The BFF and backend deduplicate within their own process and retention limits. Restarts, multiple workers and expiry limit the guarantee. A known idempotency conflict stays blocked after refresh.

## Responses and errors

Backend clarification questions and infeasibility reasons appear as returned, with edits for trip details or preferences. HTTP 503 with a usable persistence-failed draft has its own recovery screen and action to open that draft. Structured 422 issues map back into the F1.6 forms. Authorization, conflicting keys, size limits, upstream errors and service unavailability are shown with specific guidance. Support references are sanitized before display and can be copied. Malformed success responses are treated as uncertain.

The complete planning response is retained in memory and, where available, same-tab session storage. That includes day activities, validation and generation metadata, warnings, data limitations, photo metadata, manual gallery references, and request information. The saved route reads the saved detail as the current record and can show the returned planning draft when that read fails. An unsaved view preserves its selected response across refresh. The result routes display actual days and activity times in a compact outline. The full journal, enrichment controls and trip history experience remain later work. Storage denial or quota limits can prevent refresh recovery. Credentials are held by the existing BFF.

## Responsive and visual verification

Browser checks cover 360, 390, 768, 1280, 1440 and 1920 pixels. They exercise reduced motion, hidden-tab pause, route cleanup, keyboard-accessible controls, axe checks on desktop and mobile and horizontal overflow. Playwright MCP additionally checked the desktop compass and a mobile timeout using mocked BFF responses.

Full-page captures are under `frontend/test-results/f17/`.

- `generation-1440.png` and `generation-390.png` show the compass, with reduced motion at 390px.
- `clarification-1440.png` and `clarification-390.png` show backend clarification.
- `persistence-1280.png` shows the usable draft recovery.
- `mcp-generation-desktop.png` and `mcp-timeout-mobile.png` are the Playwright MCP captures.

## Controlled live smoke test after approval

1. Confirm the existing local frontend and backend are running on loopback, the frontend origin is in the BFF allowlist, and the itinerary access key, database and provider credentials are configured through server environment settings. Use an authorized local history account or test history.
2. Enter a one-day trip with one destination and one traveller. Complete validation and click Generate once. Observe the browser request metadata and confirm one unified planning POST with an idempotency key. Keep request bodies and authorization data out of shared logs and screenshots.
3. On a draft response, confirm its itinerary ID matches the subsequent saved-detail GET and that the saved trip appears in Check My Trips. Verify the day outline and record whether photography was partial or unavailable without issuing a separate image lookup. For a blocked or uncertain response, record the returned outcome or support request ID and check recent trips before any retry.

All automated planning calls used mocks. The remaining live check is the complete BFF-to-backend-to-provider path with actual persistence and photo metadata. F1.8 can consume the full planning response or read the saved detail by ID to build the journal.

## Results

- Typecheck, lint and production build passed on the final implementation.
- Vitest passed all 54 tests, including the 48-case F1.6 baseline.
- The full browser run on isolated port 3016 passed all 41 tests, including the 25-case baseline. After refining the review status link, refresh recovery and the compact result outline, all 26 affected planner and generation cases passed again.
- Git diff checks passed. FastAPI, PostgreSQL schemas, BFF security and original Stitch exports were preserved.
