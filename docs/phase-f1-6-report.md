# Phase F1.6 — Trip details, preferences and validated review

## Routes and Stitch comparison

- `/plan` collects trip details and optional timing and routing.
- `/plan/preferences` offers six accommodation cards, suggestions and custom avoidance chips, and a character-counted instructions field.
- `/plan/review` displays the planning service’s normalized requirements, defaults, derived values and warnings.
- `/plan/generating` confirms the validated handoff for Phase F1.7.

The original Stitch HTML for screens 2–4 and its desktop, tablet and mobile captures guided the implementation. Screens 2 and 3 retain the five-to-seven editorial split, image-side headline, ivory form and three-step indicator. The review retains the centered content column, two summary cards, edit actions and final CTA. The layouts reuse the shared Playfair Display and Inter typography, Material Symbols, Deep Forest, Warm Ivory, header and footer.

The reference renders had unavailable Google-hosted images. The planner uses the existing licensed Himalayas and Kyoto pagoda photographs as editorial imagery, with their source and licence information in Photography Credits. The images do not represent a traveller’s chosen destinations. The Stitch photo quantity slider and review row are omitted.

## Draft and field contracts

The shared plan layout owns a typed draft. Navigation preserves it in memory, with same-tab recovery from session storage and a memory-only fallback when storage fails. Validation payloads contain only supported fields. The draft distinguishes an untouched default from a choice the traveller explicitly made. Prerequisite guards return incomplete direct entry to the earliest required step. Start over asks for confirmation before clearing the draft.

Starting location, one or more ordered destinations, and traveller count are the three required inputs. Locations are limited to 200 characters, destinations to 50 entries, and travellers to whole numbers from 1 through 100. Enter, Add, multiline paste, and keyboard-accessible reorder buttons are supported. Commas stay inside geographic labels. Preferences accept the six backend accommodation values, up to 30 avoidance entries of 200 characters each, and 4,000 characters of special instructions.

The date controls keep local calendar strings. The frontend checks date order, conflicting explicit durations and the 14-day generation limit, including inclusive ranges. The backend derives a missing timing field from the other two when possible. Round trip defaults to the origin. A one-way ending location can be left blank.

## Validation and generation handoff

Review posts through the existing same-origin BFF with its required request header and the generated travel types. The frontend adapter uses `toTravelRequirementsInput()`. Validation requests omit `images_per_site`. The handoff uses the existing automatic request builder, which applies the internal maximum of eight photographs per attraction.

The review shows backend normalization and warnings, with badges based on returned default and derivation metadata. Unresolved timing or endpoint values are marked undecided. Field and indexed issues link to the relevant edit step. Unmapped issues, connection failures, timeouts and malformed responses show a recoverable summary. Support details include the request ID when available. Review requests abort on departure and their results are bound to the current draft.

The final CTA becomes enabled after current validation succeeds. It prepares an in-memory handoff with the validation result, original input, automatic planning payload and logical idempotency key. The same draft retains its submission identity within the tab. An edit resets that identity. The generation shell makes no planning request. Reloading the shell returns to review to rebuild and revalidate the handoff from the recovered draft.

## Responsive design and captures

Playwright checks the three screens at 360, 390, 768, 1280, 1440 and 1920 pixels for horizontal overflow and unexpected console errors. GSAP handles editorial entrances and the review reveal. Motion handles chip insertion, removal and position changes and error feedback. Reduced motion is respected. The visual pass used Playwright MCP with mocked validation, alongside the original HTML and local Stitch captures.

Full-page browser captures are generated under `frontend/test-results/f16/`:

| Screen | Desktop | Mobile with reduced motion |
| --- | --- | --- |
| Details with a destination | `details-populated-1440.png` | `details-populated-390-reduced-motion.png` |
| Preferences with a selected card | `preferences-selected-1440.png` | `preferences-selected-390-reduced-motion.png` |
| Normalized review | `review-normalized-1440.png` | `review-normalized-390-reduced-motion.png` |

The required-field error capture is `validation-errors.png` in the same directory.

## Verification and F1.7 readiness

The pre-change F1.5 run on port 3016 passed 14 of 15 tests on the first run. At 768 pixels the landing accessibility scan sampled a scroll reveal while its opacity was changing. That test passed when rerun against the baseline. The final suite waits for settled section opacity before scanning and verifies the landing CTA opens the completed planner.

- TypeScript typecheck, ESLint and production build passed.
- Vitest passed 48 tests.
- Playwright passed 25 tests on port 3016, including the 15 existing cases and 10 planner cases. The browser suite uses mocked validation to cover input errors, recovery, ordered chips, defaults and derivation, service failures, stale responses, generation handoff, responsive layout and reduced motion.
- The backend, schema and original Stitch references were preserved. Live Gemini, Wikimedia and itinerary generation were outside the verification run.

The handoff is ready for F1.7 to consume. Provider execution, progress, blocked outcomes and generation recovery belong to that phase. The final visuals use licensed substitutes for the unavailable Stitch photographs, so their crops and lighting differ from the original intent.
