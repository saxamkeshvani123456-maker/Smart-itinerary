# Smart Itinerary

Smart Itinerary is an AI-powered travel planner in development. Phase 1.5 adds itinerary generation, independent validation, and a reproducible quality evaluation suite. See the [roadmap](docs/roadmap.md) for the rest of Phase 1.

## Install and start on Windows

From the repository root, run the following in PowerShell. Python 3.12 is preferred. If it is unavailable, use an installed Python 3.12 or newer. If `backend/.venv` already exists, skip the virtual environment creation command.

```powershell
Set-Location .\backend
# Use python -m venv .venv if your compatible Python is not registered as 3.12.
py -3.12 -m venv .venv
$env:PIP_CACHE_DIR = Join-Path (Get-Location).Path '.venv\pip-cache'
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m app
```

Creating `.env` is optional. The application reads `backend/.env` if present and gives environment variables precedence. Skip the copy if you have already configured the file. The service starts with defaults and requires no credentials or external services.

| Setting | Default | Purpose |
| --- | --- | --- |
| `APP_NAME` | `Smart Itinerary API` | API title and status metadata |
| `APP_VERSION` | `0.1.0` | OpenAPI and status version |
| `APP_ENVIRONMENT` | `development` | One of `development`, `test` or `production` |
| `APP_HOST` | `127.0.0.1` | Uvicorn bind address |
| `APP_PORT` | `8000` | Uvicorn bind port |
| `APP_LOG_LEVEL` | `INFO` | Minimum log level |
| `APP_DEBUG` | `false` | Use debug-level Uvicorn logging when enabled |

## API

| Endpoint | Response |
| --- | --- |
| `GET /health` | Process liveness as `{"status":"ok"}` |
| `GET /api/v1/status` | Status, application name, version and environment |
| `POST /api/v1/travel-requirements/validate` | Normalized travel requirements, applied defaults, derived values and warnings |
| `POST /api/v1/itineraries/generate` | Independently checked draft, clarification request, or infeasibility explanation |
| `POST /api/v1/itineraries/images` | Licensed image metadata for attractions in an existing itinerary |
| `GET /docs` | Swagger UI |
| `GET /openapi.json` | OpenAPI document |

The server assigns an `X-Request-ID` to each response and includes the same identifier in JSON error bodies and request logs. Errors use an `error` object with a stable `code` and a safe `message`. Request logs include the HTTP method, route template where available, status and elapsed time. Exception messages, request bodies and query strings are kept out of these logs.

## Unified itinerary planning

See the [frontend integration guide](docs/frontend-integration.md) for the endpoint and response reference, and the [backend final report](docs/backend-final-report.md) for measurements and live smoke commands.

POST /api/v1/itineraries/plan accepts the same flat JSON as itinerary generation plus optional images_per_site (integer 1 to 8, default 4). It validates the generated draft, saves it when local history is authorized, then looks up attraction photos and saves their metadata. Provider calls run outside database transactions. Clarification and infeasibility outcomes skip persistence and photo lookup.

The version 1.0 response adds outcome, automatic_images keyed by destination ID, manual_gallery_ids, image_availability, missing_image_destination_ids, warnings, stages, and total_duration_ms to the existing generation fields. The original generation metadata and validation report remain available. Galleries contain URLs and attribution metadata. A newly generated itinerary has no manual associations. Retrieve the saved itinerary to see associations added later.

- complete means every attraction reached the requested gallery size. partial means some photos were found and at least one gallery is short. unavailable means no photographs were found. not_applicable means enrichment was skipped or the itinerary has no attractions.
- Photo lookup and image metadata save failures return the draft with warnings. Successful photo lookups survive the cutoff. To recover, send the returned itinerary to POST /api/v1/itineraries/images with itinerary_id as a query parameter and the itinerary key. This does not call Gemini. Without a saved ID, omit the query parameter. Manual photographs use the existing gallery endpoints.
- Generation failures use the existing error codes. An unconfirmed draft save returns HTTP 503 with outcome persistence_failed, the validated draft, and a save warning. Check history before starting a new plan if the database commit could not be confirmed.
- stages contains final timings, with generation and deterministic validation combined. There is no live progress stream. A future client can show a pending state, then render the returned stage results.

The existing generation deadlines still apply. ITINERARY_PLAN_IMAGE_TIMEOUT_SECONDS defaults to 25 seconds (1 to 90), including time queued behind the shared image service's four concurrent lookups. Each persistence stage has a 15-second ceiling. Allow the sum of these budgets in the calling client's timeout.

### Local idempotency

With authorized trip history, send an optional Idempotency-Key header of 1 to 128 letters, digits, periods, underscores, colons or hyphens. Identical input under the same key shares one operation within a single server process. Replays retain the original stage results, set replayed to true, and receive a new request ID. Omitting images_per_site is equivalent to explicitly sending 4. Different input under an active key returns HTTP 409 with idempotency_conflict.

The process keeps up to 32 keys for 15 minutes after completion. It returns HTTP 503 with idempotency_capacity when full. A disconnected caller does not cancel shared keyed work. Graceful shutdown cancels pending work. Generation errors release the key for an explicit retry. A response with an unconfirmed save remains replayable within the retention period. A replay with a saved ID reads the current authorized draft and gallery references from PostgreSQL. The warnings and timings describe the original attempt. Replaying a deleted saved trip returns 404. Restarts, multiple workers, and expiry limit the guarantee. External provider execution and database commits are not exactly once.

Keep the shared history key server-side. Existing loopback and ownership rules apply. Manual galleries still require their own key. Production use requires separate authentication and durable idempotency design. No schema migration is needed beyond 1803_saved_itineraries.

### Jaipur live test in PowerShell

Use the existing private Gemini and trip history settings. Start the backend with the following commands.

```powershell
Set-Location 'D:\Smart-itinerary\backend'
.\.venv\Scripts\python.exe -m app
```

In a second PowerShell window, run this example when you are ready to make live Gemini and Wikimedia requests.

```powershell
$key = Read-Host 'Local itinerary key' -AsSecureString
$headers = @{
    'X-Itinerary-Key' = [System.Net.NetworkCredential]::new('', $key).Password
    'Idempotency-Key' = [guid]::NewGuid().ToString()
}
$body = @{
    starting_location = 'Jaipur, Rajasthan, India'
    destinations = @('Hawa Mahal, Jaipur, Rajasthan, India', 'Amer Fort, Jaipur, Rajasthan, India')
    traveller_count = 2
    trip_duration_days = 2
    images_per_site = 4
} | ConvertTo-Json -Depth 4
$plan = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/v1/itineraries/plan' -Headers $headers -ContentType 'application/json' -Body $body -TimeoutSec 180
$plan | Select-Object itinerary_id, outcome, image_availability, stages, warnings | ConvertTo-Json -Depth 8
if ($plan.itinerary_id) {
    Invoke-RestMethod -Uri ("http://127.0.0.1:8000/api/v1/itineraries/saved/{0}" -f $plan.itinerary_id) -Headers $headers
}
```

To repeat the mocked overhead measurement from backend, run the following command.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_plan.py -k measure -s
```

On Windows 11 with Python 3.14.4, 24 mocked ASGI requests per endpoint measured 1.58 ms median and 2.73 ms p95 for generation versus 1.84 ms median and 3.23 ms p95 for planning. Planning work after generation measured 0.20 ms median and 0.40 ms p95. This run excludes network and database latency.

## Travel requirements

Send a JSON object with the following fields. The request body limit is 256 KiB.

| Field | Input | Default when omitted |
| --- | --- | --- |
| `starting_location` | Required text, 1–200 characters | — |
| `destinations` | Required array of 1–50 city or attraction labels, 1–200 characters each | — |
| `traveller_count` | Required JSON integer from 1 to 100 | — |
| `start_date`, `end_date` | Optional ISO calendar dates in `YYYY-MM-DD` format | `null` unless derived |
| `trip_duration_days` | Optional positive JSON integer | `null` unless derived |
| `trip_type` | Optional `round_trip` or `one_way` | `round_trip` |
| `ending_location` | Optional text, up to 200 characters | Starting location for round trips, otherwise `null` |
| `accommodation` | Optional `auto`, `standard`, `affordable`, `luxury`, `hostel`, or `resort` | `auto` |
| `avoid_preferences` | Optional array of up to 30 strings, up to 200 characters each | `[]` |
| `special_instructions` | Optional natural language, up to 4,000 characters | `null` |

Omitted values, explicit `null`, and blank strings in optional fields are treated as unspecified. Integers must be JSON integers. The validator trims outer whitespace, preserves geographic labels and their order, removes exact duplicates after trimming, and drops blank avoid preferences. A blank destination is an error. Special instructions retain their wording, line breaks and internal spacing.

Two dates determine the inclusive duration. Either date plus a duration determines the other date. Three explicitly supplied values must agree. When there is only one of the three values, the other two remain unspecified. The validator checks for reversed dates and derived dates outside years 0001–9999.

For round trips, explicit start and end labels are compared without regard to case or whitespace. A label may omit a trailing comma-separated qualifier, such as `Delhi` versus `Delhi, India`. The validator preserves the supplied labels and does not resolve geographic aliases. A one-way trip may leave the ending location unspecified.

### Example

```powershell
$body = @{
    starting_location = 'Kyoto, Japan'
    destinations = @('Fushimi Inari Taisha', 'Nara, Japan')
    traveller_count = 2
    start_date = '2027-04-10'
    trip_duration_days = 3
    trip_type = 'one_way'
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/v1/travel-requirements/validate' -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 6
```

```json
{
  "normalized_requirements": {
    "starting_location": "Kyoto, Japan",
    "destinations": ["Fushimi Inari Taisha", "Nara, Japan"],
    "traveller_count": 2,
    "start_date": "2027-04-10",
    "end_date": "2027-04-12",
    "trip_duration_days": 3,
    "trip_type": "one_way",
    "ending_location": null,
    "accommodation": "auto",
    "avoid_preferences": [],
    "special_instructions": null
  },
  "applied_defaults": {
    "ending_location": null,
    "accommodation": "auto",
    "avoid_preferences": [],
    "special_instructions": null
  },
  "derived_values": {"end_date": "2027-04-12"},
  "warnings": []
}
```

`applied_defaults` includes only values supplied by the system. An explicitly requested `auto` stays visible in the normalized requirements and is absent from the defaults. `derived_values` contains only calculated dates or durations. Warnings report removed entries using `field`, `code`, and `message`.

Invalid inputs return HTTP 422 with an `issues` array alongside `error` and `request_id`. Each issue has a `field` path, `code`, and `message`. A path such as `["destinations", 1]` identifies the second destination. Unsupported keys and invalid JSON are reported at `["body"]` without echoing the keys or submitted text. Oversized bodies return HTTP 413.

```json
{
  "error": {"code": "validation_error", "message": "The request contains invalid or missing data."},
  "request_id": "6c99a1bcaf704516955cb7d3ef6a5969",
  "issues": [
    {"field": ["traveller_count"], "code": "greater_than_equal", "message": "Enter a value of at least 1."}
  ]
}
```

## Gemini integration

The provider uses Google's official `google-genai` Python SDK with asynchronous requests and native JSON Schema structured output. It accepts system instructions, a user input string or Pydantic input model, and a Pydantic response model. Future callers can pass Phase 1.2's `normalized_requirements` directly. The provider validates returned JSON independently, including required fields and types, and rejects empty, blocked, truncated, or otherwise invalid output. Use response schemas supported by the [Gemini structured output API](https://aistudio.google.com/docs/structured-output?generate-content=true).

The FastAPI lifespan owns one provider per application instance. The provider creates the SDK and HTTP clients on first use and closes them at shutdown. Health, status, and travel validation operate independently of Gemini. The diagnostic is a local command with a fixed, synthetic request.

| Setting | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | Unset | Gemini Developer API key. Keep it in the ignored `backend/.env` or supply it through your environment. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | A stable, lightweight model that supports structured output. The ID is configurable. |
| `GEMINI_TIMEOUT_SECONDS` | `20` | Overall elapsed limit, including retries and backoff. Each attempt is also capped at 10 seconds. |
| `GEMINI_MAX_RETRIES` | `2` | Additional attempts after the first, up to five configurable retries. |
| `GEMINI_MAX_OUTPUT_TOKENS` | `512` | Maximum output tokens under the existing configuration, including the local diagnostic. |

Use a key from [Google AI Studio](https://aistudio.google.com/docs/api-key). From the repository root, install the SDK in the existing virtual environment and open the ignored environment file. Set `GEMINI_API_KEY` in the editor, save it, and close the editor before running the diagnostic.

```powershell
Set-Location 'D:\Smart-itinerary\backend'
$env:PIP_CACHE_DIR = Join-Path (Get-Location).Path '.venv\pip-cache'
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad.exe .env
.\.venv\Scripts\python.exe -m app.ai.diagnose
```

Running the diagnostic makes a live Gemini request and can consume quota. Success prints a model ID, request ID, elapsed time, attempt count, and any token counts Gemini returned. Failure prints a sanitized JSON error and exits with status 1. An absent `usage` event field or a diagnostic `null` usage value means the provider supplied no counts. Individual missing counts are omitted.

The adapter retries rate limits, timeouts, transient network failures, and HTTP 500, 502, 503, and 504 responses. It uses randomized exponential backoff and respects `Retry-After` or Google RPC retry hints within the remaining deadline. For a rate limit with a positive retry hint, it keeps the `ai_rate_limited` error if waiting would leave less than one configured attempt window. The SDK is limited to one attempt per call. Authentication failures, permanent request errors, safety blocks, and invalid structured responses are not transport retries. The itinerary service can use its single semantic correction on eligible schema violations.

On failure, the diagnostic reports sanitized fields such as `failure_kind`, `upstream_status`, `last_attempt_ms`, `retry_after_seconds`, and `retry_skipped` when available. `upstream_quota` means Gemini returned quota details with HTTP 429. `upstream_http` with status 503 means Gemini returned an unavailable response. Local deadlines and connection/read timeouts have separate categories. For a one-request live diagnostic, set `GEMINI_MAX_RETRIES=0` in the current shell before running the command and restore your prior shell setting afterward. This does not require editing `.env`. No raw provider errors or credential values are printed.

Structured events record the request ID where available, configured model, final outcome, upstream HTTP status when known, attempts, elapsed time, and reported token counts. Events omit keys, prompts, private instructions, and raw responses. Provider account access and model availability depend on the configured key and can be checked with the manual diagnostic. The offline test suite does not verify live provider access.

## Itinerary prompt and draft contract

`app/itinerary/prompts.py` uses `itinerary-v1.5.1` for generation. It sends server-issued `req-N` references and their exact normalized labels with the rest of the travel data. It asks Gemini to leave `image_search` null. The public input fields are unchanged.

Requested attractions are mandatory visits, requested cities and regions are required stops, and discovered attractions are optional. The prompt asks the model to preserve input labels, distinguish likely aliases from genuinely different places, group nearby visits, and report location uncertainty. Significant ambiguity produces a focused clarification question. If time is short, drop optional discoveries first. A plan that still cannot satisfy mandatory constraints produces an infeasible result.

The backend reconciles destination metadata before validating each draft. A reference must agree with its original label. A legacy record without a reference can bind by an exact or uniquely normalized label that retains its geographic qualifiers. Inferred parent cities and discovered attractions carry no request reference, and transit-only locations belong in the route or schedule. When all requested labels are uniquely accounted for, a clearly separate unreferenced destination mislabeled as requested can be marked discovered locally. Duplicate or conflicting references, unresolved aliases, and missing mandatory visits still block a draft. Reconciliation leaves the activities intact.

Fixed dates and inclusive duration from Phase 1.2 constrain the plan. If duration is unspecified, the prompt asks for a recommendation based on destinations, travel, sightseeing, breaks, and lodging. With a single fixed date, the other dates must follow from that anchor and the proposed duration. Without any fixed date, days are numbered and all calendar dates stay null. Route instructions account for the origin, any stated destination order or endpoint, and the return leg of a round trip. Times, routes and travel durations are estimates. The prompt requires conflicts, uncertainty, and assumptions to be stated and treats lodging and special instructions as qualitative travel requirements.

The prompt asks for a brief duration rationale, varied nearby discoveries with no attraction quota, and full rest days only when requested or justified. It asks for alternate visiting orders and transport modes where helpful, explicit meal and transfer time, and lodging areas that fit the route with fewer avoidable moves. A sightseeing activity linked to a known optional discovery is normalized to optional when its name does not match a requested destination. A requested attraction must still have a linked mandatory visit.

### Structured result

| Part | Fields and meaning |
| --- | --- |
| Result | `planning_status` is `draft`, `clarification_required`, or `infeasible`. It includes a title, summary, assumptions, warnings, and a list of questions or reasons as appropriate. |
| Overview | Origin and endpoint, trip type, traveller count, inclusive days, overnight count, known dates, modes, and cities or regions in visiting order. |
| Destinations | Original label, recognized name and type, city, region, country, source, mandatory flag, linked attraction IDs, and uncertainty. |
| Days and activities | Numbered dates where known, day type, start and end locations, ordered activities, local time estimates and durations, transport suggestions, accommodation needs, and warnings. |
| Image search hint | Attraction and geographic terms for a future search, with no image URL field. |

A draft has an overview and at least one day. For `clarification_required` or `infeasible`, the overview is null, days are empty, and the corresponding questions or reasons are required. Destinations can retain partial recognition information. All object fields are declared, extra fields are rejected, nullable values are explicit, and the application normalizes activity IDs to forms such as `d1-a2`. Activity IDs remain stable for the same day and activity positions within a draft. Destination IDs link the draft's activities and attractions.

The [example structured itinerary](docs/itinerary-example.json) shows a flexible-date Kyoto round trip with a mandatory shrine visit, estimated local times, and a geographic image search hint. The example is illustrative, and the offline suite validates it as an `ItineraryResult`.

The adapter submits the itinerary schema as `responseJsonSchema`. It decodes Gemini's JSON, runs the itinerary's metadata preparation step, then applies strict Pydantic validation. The independent itinerary validator still checks the parsed result against the normalized request. Phase 1.5.4 preserves required fields and schema types, and never adds a missing destination or changes a scheduled activity. [Gemini structured output schema guidance](https://aistudio.google.com/docs/structured-output?generate-content=true#json-schema-support)

The previous strict parser could reject conflicting destination metadata or an invalid image hint before provenance reconciliation ran. The preparation step now binds unambiguous destinations to the server's references and original labels before those checks. Conflicting references, ambiguous labels, and unsupported fields still reach the validation and diagnostic path. For a resolved attraction, the backend builds search text from the recognized name, city, country, and region when available. If the known fields are insufficient or contain a URL, it leaves the hint null. For an unambiguously classified non-attraction, it clears inappropriate hints. Geographic facts supplied by Gemini remain unverified. The validation report tracks `provenance_repairs` and `image_hint_repairs` separately.

## Itinerary generation

The generation endpoint accepts the same JSON fields as travel validation. The service normalizes requirements, selects a profile, calls the lifespan-managed Gemini provider, and checks the model's structured result against the normalized request. The diagnostic keeps its original settings. The default Gemini 3.5 Flash-Lite model documents a 65,536-token output limit, above all three itinerary caps. The model remains configurable. [Gemini 3.5 Flash-Lite model limits](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)

| Known duration | Output token cap per attempt | Per-attempt timeout | Shared deadline |
| --- | ---: | ---: | ---: |
| 1–3 days | 4,096 | 60 s | 75 s |
| 4–7 days | 8,192 | 90 s | 120 s |
| 8–14 days or duration still unknown | 16,384 | 135 s | 180 s |

`ITINERARY_SHORT_TIMEOUT_SECONDS`, `ITINERARY_MEDIUM_TIMEOUT_SECONDS`, and `ITINERARY_LONG_TIMEOUT_SECONDS` override the shared deadlines. Each accepts 1 to 300 seconds. The initial attempt cap is 80% of the short deadline and 75% of the medium and long deadlines. Each retry and correction is capped by the time still available. A correction starts only when at least 20% of the shared deadline remains, capped at a 15-second minimum. If less time remains, the response reports the insufficient correction budget and retains any existing validation report. Restart the backend after editing `.env`.

Unknown duration selects a bounded allowance and leaves the duration for the model to recommend. Requests over 14 days return `itinerary_duration_unsupported` without calling Gemini. An automatically proposed draft over 14 days receives the same controlled error. A model may also return a feasible clarification question or explain that it cannot plan within the supported duration.

The total cap is **three provider attempts** across initial generation, one shared transient retry, and one semantic correction. Recognized schema violations, such as a missing required field or an invalid enum, can use the same correction slot as a draft with correctable itinerary issues. Schema correction receives the original requirements and sanitized diagnostics. Draft correction also receives the previously validated draft. Both return a complete replacement, which is checked independently. Malformed JSON, forbidden extra fields, truncated or blocked output, and valid clarification or infeasibility outcomes do not trigger semantic correction. The deadline includes retries, backoff, correction, and validation. Timeout responses and correlated logs report the stage, such as initial generation, correction, or validation. Provider logs can further identify the attempt, backoff, or provider response validation. Only a successfully validated draft reaches persistence. Token usage totals include reported counts only, and `token_usage_complete` indicates whether all attempts reported all counts.

### Structured-output diagnostics

`generation.structured_output_failures` appears in itinerary results and errors that have generation metadata, and the local evaluator also surfaces it directly. Categories distinguish JSON syntax, schema validation, candidate finish, and provider-response decoding. Schema failures report a total count and up to 12 issues with schema field paths, error types, and fixed guidance. Array indices are kept. Unknown field names are omitted, so an extra field is reported at its containing object. JSON syntax failures can include line and column numbers when available. These diagnostics contain no rejected values, raw responses, prompts, or credentials.

Git commit `40faeac` contains `itinerary-v1.2.0`. Compared with that commit, the Phase 1.5.2 working-tree prompt retained the core structured-output section, compressed several planning and timing instructions, and left the itinerary schema and parser unchanged. The reported v1.3.0 failure had usage metadata and no truncation signal, but the old `ai_invalid_output` code did not distinguish invalid JSON, schema or model-validator errors, non-success candidate completion, and some SDK decoding failures. The rejected output is unavailable, so the exact cause is unknown. The lightweight diagnostic used a smaller schema and does not resolve that uncertainty.

### Policy checks and limits

- The validator checks traveller count, trip type, requested place labels and qualifiers, city or region stops, linked mandatory attraction visits, and supported explicit destination ordering. Ambiguous aliases require clarification or a consistent draft. Text matching cannot establish real-world identity or infer attraction types with independent geographic evidence.
- It checks start and end anchors, inclusive days, calendar dates, route continuity, a scheduled round-trip return, and lodging nights. Same-zone overnight legs can be checked from elapsed time. For cross-zone travel the validator uses reported offsets. The checked timeline does not establish that those offsets or travel times are accurate.
- It checks chronological ordering, duration and overlaps across activity types, accommodation preference conflicts, image search hint consistency, and selected objective restrictions. Explicit night travel uses 22:00–06:00 local time, and recognized driving activities count toward supported daily driving limits. Other free-text constraints are flagged as partially checked. Missing usable image hints raise warnings.
- Extra fields are rejected at the schema boundary. The validator also flags recognizable monetary amounts and affirmative booking claims in generated prose. Phrase matching does not verify all factual claims or interpret arbitrary language.

The report distinguishes schema validity, internal consistency, request compliance, and external verification. Issues include a code, path, severity, description, correction eligibility, and activity ID where applicable. Location identity, routes, schedules, opening hours, and availability remain unverified. No provider prompt or rejected draft is included in generation error responses.

### Request and response

With the backend running and Gemini configured, submit a fixed-duration trip using the existing input contract:

```powershell
$body = @{
    starting_location = 'Kyoto Station, Kyoto'
    destinations = @('Fushimi Inari Taisha')
    traveller_count = 2
    trip_duration_days = 1
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/v1/itineraries/generate' -ContentType 'application/json' -Body $body
```

A successful HTTP 200 response has `request_id`, `itinerary`, `normalized_requirements`, `generation`, `validation`, and `data_limitations`. The [illustrative itinerary](docs/itinerary-example.json) shows the itinerary object. This excerpt shows sample metadata for a draft with one mandatory attraction:

```json
{
  "request_id": "6c99a1bcaf704516955cb7d3ef6a5969",
  "generation": {
    "prompt_version": "itinerary-v1.5.1",
    "model": "gemini-3.5-flash-lite",
    "duration_ms": 2400,
    "provider_attempt_count": 1,
    "correction_count": 0,
    "token_usage": null,
    "token_usage_complete": false
  },
  "validation": {
    "schema_valid": true,
    "internal_consistency": "passed",
    "request_constraints": "passed",
    "external_verification": "unverified",
    "issues": [],
    "provenance_repairs": 0,
    "image_hint_repairs": 1,
    "metrics": {
      "requested_destinations": 1,
      "covered_destinations": 1,
      "recognized_mandatory_attractions": 1,
      "scheduled_mandatory_attractions": 1,
      "date_consistent": true,
      "duration_consistent": true,
      "schedule_conflicts": 0
    }
  }
}
```

Invalid input and unsupported duration return HTTP 422. Missing credentials and unavailable providers return HTTP 503. Failed draft validation or malformed or truncated model output returns HTTP 502, and expired deadlines return HTTP 504. Provider safety blocks return HTTP 422 with `ai_blocked_output`. HTTP errors carry a sanitized code and request ID, and include generation or validation metadata when available. Legitimate `clarification_required` and `infeasible` results are HTTP 200 planning outcomes.

### Automatic image retrieval

Submit an existing itinerary object, such as the `itinerary` value returned by the generation endpoint. The API selects attraction destinations and returns one result per attraction. It searches Wikimedia Commons first and uses Wikipedia page image discovery as a fallback; fallback images still require Wikimedia license metadata. Retrieval is independent of Gemini and never changes itinerary validation.

```powershell
$generated = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/v1/itineraries/generate' -ContentType 'application/json' -Body $body
$images = @{ itinerary = $generated.itinerary } | ConvertTo-Json -Depth 30
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/v1/itineraries/images' -ContentType 'application/json' -Body $images | ConvertTo-Json -Depth 10
```

Each result includes a destination ID and `found`, `missing`, or `unavailable` status. Found results contain original and thumbnail URLs, provider, image title, sanitized author and attribution, license name and URL, source page, and available dimensions. Requests use a descriptive User-Agent, bounded concurrency, short timeouts, one retry for rate limits or provider errors, duplicate request coalescing, and an in-memory TTL cache. Only HTTPS Wikimedia image hosts and source pages are accepted. Tests mock provider responses and make no live Wikimedia calls.

Run focused checks from `backend` with `.\.venv\Scripts\python.exe -m pytest tests\test_images.py`.

### Quality evaluation

From `backend`, run the deterministic offline suite. It replays 15 synthetic cases without spending Gemini quota. The new `mixed-quality-baseline` case reconstructs the reported nine-day draft's symptoms rather than replaying the original response. It covers sparse sightseeing, unexplained rest days, a 600-minute drive, missing meal or transfer detail, and mandatory flags on optional discoveries. Evaluation reports destination coverage, schedule and accommodation consistency, elapsed time, token usage where reported, and correction count. Offline timing measures replay overhead.

Successful drafts include a separate `validation.quality` report with activity counts, overnight location changes, and descriptive warnings. Meal checks use local windows around 08:00–10:00, 12:00–14:00, and 18:00–20:00 on schedules that span most of a window. Driving checks flag identifiable individual legs over four estimated hours. A rest-only day is flagged when the request does not ask for one and the schedule gives no recognizable recovery reason. Transfer checks flag schedules where movement may be implicit. These checks are proxies: they do not establish whether a route is efficient, an attraction is relevant, or a meal or transfer is actually available. Quality warnings do not trigger correction or rejection. Existing checks such as explicit night-travel and driving restrictions still apply independently.

```powershell
.\.venv\Scripts\python.exe -m app.itinerary.evaluate
```

With explicit authorization and a configured key, run one live case at a time. These commands use your configured model and print actual reported token usage, elapsed time, schema status, truncation, and any validation issues or corrections. Each invocation evaluates one case and may use the same bounded attempts as the endpoint.

```powershell
.\.venv\Scripts\python.exe -m app.itinerary.evaluate --live --case single-city
.\.venv\Scripts\python.exe -m app.itinerary.evaluate --live --case mixed-destinations
.\.venv\Scripts\python.exe -m app.itinerary.evaluate --live --case mixed-quality-baseline
.\.venv\Scripts\python.exe -m app.itinerary.evaluate --live --case fixed-dates
```

### Replay the mixed-destination provenance regression

After configuring Gemini, start the backend with `Set-Location 'D:\Smart-itinerary\backend'` and `.\.venv\Scripts\python.exe -m app`. Run this exact request from a second PowerShell window only when you intend to make a live call:

```powershell
$body = @{
    starting_location = 'Ahmedabad'
    destinations = @('Jaipur', 'Lake Pichola', 'Jodhpur')
    traveller_count = 4
    accommodation = 'auto'
    avoid_preferences = @('Night travel')
    special_instructions = 'Include famous historical attractions and sufficient rest periods.'
} | ConvertTo-Json -Depth 4
try {
    $result = Invoke-RestMethod -Method Post -ContentType 'application/json' -Body $body -Uri 'http://127.0.0.1:8000/api/v1/itineraries/generate'
} catch {
    if (-not $_.ErrorDetails.Message) { throw }
    $result = $_.ErrorDetails.Message | ConvertFrom-Json
}
$result | Select-Object request_id, error, generation, validation | ConvertTo-Json -Depth 10
```

Compare `generation.correction_count`, `provider_attempt_count`, `duration_ms`, and reported token totals with `validation.provenance_repairs`, destination coverage, quality warnings, and validation issue codes. The subsequent successful `itinerary-v1.2.0` run took 11,654.34 ms and used 6,851 reported tokens, one provider attempt, and no correction. That single sample describes the observed draft, not a benchmark. Repeat the same input and model across a small authorized sample to compare planning outcomes and quality signals. No live requests were run for Phase 1.5.2.

## Manual attraction galleries

Manual image management runs in development on loopback only. Keep the API on your own machine, without a reverse proxy or network forwarding. Gallery keys grant read and write access to their gallery. Keep keys private. Production requires authentication and itinerary ownership checks.

`IMAGE_DATABASE_PATH` defaults to `data/manual-images.sqlite3` relative to the working directory. After cutover, PostgreSQL stores the gallery binding, key hash, image metadata, optimized JPEG and thumbnail. The upload limit is 5 MiB, with a decoded limit of 40 million pixels and eight manual photographs per gallery. Still JPEG, PNG and WebP inputs are accepted. Output is oriented, stripped of metadata, and capped at 1920 pixels on the longest side, with a 480-pixel thumbnail.

### Test in Swagger

1. Start the backend in development on `127.0.0.1` and open `http://127.0.0.1:8000/docs`.
2. Run `POST /api/v1/itineraries/images/manual/galleries`. Use the full object from [the itinerary example](docs/itinerary-example.json) as the `itinerary` value and copy an attraction's `destination_id` into `destination_id`. Save the returned `gallery_id` and `access_key`.
3. Click **Authorize** and enter the raw `access_key` for the `X-Gallery-Key` scheme. In `POST /api/v1/itineraries/images/manual/{gallery_id}`, enter the gallery ID, choose a file under `photograph`, and execute. Save the returned `image_id`.
4. Run `GET /api/v1/itineraries/images/manual/{gallery_id}/{image_id}/{variant}` with both IDs and variant `file` or `thumbnail`. Expect HTTP 200 with JPEG bytes.
5. For a combined gallery, send the same itinerary to `POST /api/v1/itineraries/images` with the optional `gallery_id` query parameter and the gallery key. This also runs automatic image discovery. Manual images are appended, and the automatic status and cover fields keep their existing meaning.
6. Run `DELETE /api/v1/itineraries/images/manual/{gallery_id}/{image_id}` with the same IDs and key. Expect HTTP 204. Repeating the GET should return HTTP 404.

## PostgreSQL foundation

Phase 1.8.1 adds a pooled PostgreSQL connection using SQLAlchemy 2 and Psycopg 3. FastAPI owns one async engine per process, opens connections on demand, and disposes the pool at shutdown. The typed transaction context in `app/db/database.py` commits or rolls back and closes its session. The pool allows five concurrent connections per process with no overflow. Pool acquisition and each connection attempt have five-second limits. The app sets a five-second PostgreSQL statement timeout. Phase 1.8.2 adds an explicit cutover for manual photographs.

Run this in PowerShell and edit the ignored file locally.

```powershell
Set-Location 'D:\Smart-itinerary\backend'
$env:PIP_CACHE_DIR = Join-Path (Get-Location).Path '.venv\pip-cache'
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
Start-Process notepad.exe -ArgumentList '.env' -Wait
```

Set `DB_HOST=localhost`, `DB_PORT=5432`, `DB_NAME=smart_itinerary`, and `DB_USER=smart_itinerary_user`. Set `DB_PASSWORD` to your password in the editor. Use dotenv quoting for spaces or comment characters and enter the password as text without URL encoding. For a password containing a literal dotenv expansion such as `${NAME}`, supply `DB_PASSWORD` as a process environment variable via your local secret tooling. The connection URL is built from separate fields and is never written to Alembic configuration.

```powershell
.\.venv\Scripts\python.exe -m app.db.diagnose
$LASTEXITCODE
```

On Windows, both `python -m app` and the diagnostic select an asyncio selector loop for async Psycopg. If launching Uvicorn directly on Windows, pass `--loop app.core.event_loop:selector_loop`. Alembic uses synchronous Psycopg.

The read-only `SELECT 1` probe reports connection status and exits with 0 on success or 1 on failure. With the app running, `Invoke-RestMethod http://127.0.0.1:8000/api/v1/status/database` performs the same check. A failed database probe returns HTTP 503 with `database_unavailable`. The separate `/health` endpoint reports process liveness.

Alembic configuration lives in `backend/alembic.ini` and `backend/migrations/`. Check the migration setup offline with `.\.venv\Scripts\python.exe -m alembic upgrade head --sql`. The manual image revision is `1802_manual_images` and the saved itinerary revision is `1803_saved_itineraries`.

The default test suite uses mocked PostgreSQL connections. To run the optional integration test, first provision a separate database such as `smart_itinerary_test` and grant the configured user access. Run from `backend`.

```powershell
$env:DB_TEST_NAME = 'smart_itinerary_test'
.\.venv\Scripts\python.exe -m pytest tests/test_database.py -k integration
Remove-Item Env:DB_TEST_NAME
```

## Manual image migration to PostgreSQL

Set the PostgreSQL connection fields in the ignored `backend/.env` and leave `IMAGE_STORAGE_BACKEND=sqlite` until verification passes. Stop the app and any other SQLite writers before copying the database, and leave them stopped through cutover. The command requires a quiescent snapshot without WAL or journal sidecars. If your SQLite database uses WAL, create a consistent standalone backup with SQLite's backup facility before proceeding.

Run from PowerShell. Replace the source path if you configured a different `IMAGE_DATABASE_PATH`.

```powershell
Set-Location 'D:\Smart-itinerary\backend'
$source = (Resolve-Path '.\data\manual-images.sqlite3').Path
foreach ($suffix in '-wal', '-journal', '-shm') {
    if (Test-Path -LiteralPath "$source$suffix") { throw 'Use a standalone SQLite backup.' }
}
$backup = Join-Path (Split-Path $source -Parent) ("manual-images-backup-{0}.sqlite3" -f [guid]::NewGuid())
Copy-Item -LiteralPath $source -Destination $backup -ErrorAction Stop
.\.venv\Scripts\python.exe -m alembic upgrade head
if ($LASTEXITCODE) { throw 'Schema migration failed.' }
.\.venv\Scripts\python.exe -m app.images.migrate --source $backup --dry-run
if ($LASTEXITCODE) { throw 'Dry run failed.' }
.\.venv\Scripts\python.exe -m app.images.migrate --source $backup
if ($LASTEXITCODE) { throw 'Image migration failed.' }
.\.venv\Scripts\python.exe -m app.images.migrate --source $backup --dry-run
if ($LASTEXITCODE) { throw 'Post-migration verification failed.' }
Start-Process notepad.exe -ArgumentList '.env' -Wait
```

The final dry run should report `previously_verified: true` with zero records to insert. Compare the gallery and image counts against the earlier report. The migration verifies metadata and SHA-256 for both image streams before committing. Conflicting or unrelated records abort the initial transfer. After verification, repeats verify existing records and cannot recreate subsequently deleted images. Keep the SQLite backup.

In the editor set `IMAGE_STORAGE_BACKEND=postgresql`, then start the app with `.\.venv\Scripts\python.exe -m app`. Verify an existing photograph through its file and thumbnail routes using the original gallery key. PostgreSQL storage requires the committed verification record. A missing record or PostgreSQL failure returns HTTP 503 for manual storage operations.

The migration integration test requires `MANUAL_IMAGES_TEST_URL` from local secret tooling. Use a `postgresql+psycopg` URL for a disposable database ending in `_test`. The test creates an isolated schema in that database. Run `.\.venv\Scripts\python.exe -m pytest tests/test_postgres_images.py` from `backend`.

## Saved itineraries

Phase 1.8.3 stores the original request, validated itinerary, normalized requirements, validation report and generation metadata in PostgreSQL JSONB. Trip history lists indexed summaries. Automatic gallery records contain URLs and attribution metadata. Manual galleries keep their existing PostgreSQL BYTEA storage.

Run the migration using the configured PostgreSQL connection.

```powershell
Set-Location 'D:\Smart-itinerary\backend'
.\.venv\Scripts\python.exe -m alembic upgrade head
if ($LASTEXITCODE) { throw 'Schema migration failed.' }
.\.venv\Scripts\python.exe -m alembic current
Start-Process notepad.exe -ArgumentList '.env' -Wait
```

In `.env`, use `APP_ENVIRONMENT=development`, `APP_HOST=127.0.0.1`, and `IMAGE_STORAGE_BACKEND=postgresql`. Set `ITINERARY_ACCESS_KEY` privately to a random high-entropy secret. Start with `.\.venv\Scripts\python.exe -m app`. When configured, local generation requires this key and saves successful drafts automatically. Generation without configured history keeps its stateless behavior. A save failure returns HTTP 503 and does not retry Gemini.

In Swagger at `http://127.0.0.1:8000/docs`, authorize `X-Itinerary-Key` with the configured value. Generate a draft with the following request body. This operation uses Gemini.

```json
{"starting_location":"Kyoto, Japan","destinations":["Fushimi Inari Taisha, Kyoto, Japan"],"traveller_count":2,"trip_duration_days":2}
```

1. Send the body to `POST /api/v1/itineraries/generate` and save the returned `itinerary_id` and the full `itinerary` object.
2. Call `GET /api/v1/itineraries/saved/{itinerary_id}` for the snapshot and stored image references. Call `GET /api/v1/itineraries/saved?limit=10&offset=0` for summaries. Continue using the returned `next_offset` when present. Both GET operations read PostgreSQL only.
3. Call `POST /api/v1/itineraries/images` with the ID in the `itinerary_id` query parameter and body `{"itinerary": <full itinerary object>, "images_per_site": 4}`, replacing the placeholder with the returned JSON object. This operation uses Wikimedia, and saves successful results. Partial success is retained and missing or unavailable provider results do not replace stored photos.
4. To use manual photos, create a gallery with the same itinerary and a saved attraction's destination ID, or use an existing gallery created from that exact itinerary. Authorize `X-Gallery-Key` as well. Call `POST /api/v1/itineraries/saved/{itinerary_id}/galleries` with `{"gallery_id":"<existing-gallery-uuid>"}`, replacing the placeholder with its UUID. For a combined view send another image request as in step 3, adding the `gallery_id` query parameter and keeping both keys authorized.
5. Call `DELETE /api/v1/itineraries/saved/{itinerary_id}` to delete the snapshot, its automatic image metadata and its gallery links. The independently keyed manual galleries remain available through their existing routes.

Trip history uses one local shared access key. The database stores its hash as the owner identifier. Keep the key and database private, and keep the app on loopback without a proxy. Changing the configured key changes which saved records are visible. Production use requires user authentication, per-user ownership and a supported key rotation process. The integration test uses the same isolated `MANUAL_IMAGES_TEST_URL` setup as the image migration test. To run it from `backend`, use `.\.venv\Scripts\python.exe -m pytest tests/test_saved_itineraries.py`.

## Database regression and benchmark

Run the full suite against an isolated local PostgreSQL instance or a dedicated loopback test database. Supply `MANUAL_IMAGES_TEST_URL` privately as a `postgresql+psycopg` URL with a database name ending in `_test`. Use a test role that can create and drop schemas in that database. For the Phase 1.8.1 connection test, also set `DB_TEST_NAME` and use test-instance connection settings in the shell. Keep `DB_NAME` distinct from the test database name. These shell settings do not require editing the development `.env`.

```powershell
Set-Location 'D:\Smart-itinerary\backend'
$env:DB_TEST_NAME = 'smart_itinerary_test'
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pytest tests/test_database_regression.py tests/test_postgres_images.py tests/test_saved_itineraries.py
.\.venv\Scripts\python.exe tests/db_benchmark.py --samples 24 --concurrency 10
```

The regression and benchmark harness rejects non-loopback hosts, database names that fail the dedicated test naming rule, and URL query overrides. It verifies the actual database name before creating or dropping its randomly named schema. Each schema contains synthetic records and is removed when the run ends. SQLite migration tests use temporary fixture copies. Provider calls are mocked in automated tests. A skipped integration test means the database path was not verified.

This phase fixed Swagger's gallery association entry to describe both keys in a single requirement. Saved-trip retrieval now reads its snapshot and gallery links in one PostgreSQL statement so a concurrent deletion cannot split the result across two database snapshots. Automatic gallery updates lock and read the image metadata without loading the itinerary JSONB. A regression test checks the executed history query for a summary-only projection.

### Local benchmark sample

One local run used Windows 11, Python 3.14.4, PostgreSQL 18.7, and a five-connection pool. It used 24 samples per sequential operation, 24 initial synthetic itineraries, a 20-row history page, and a 1,805,096-byte JPEG that produced a 1,652,820-byte stored image. The mixed load used 72 save, retrieval, and list operations in batches of 10.

| Operation | Median (ms) | p95 (ms) |
| --- | ---: | ---: |
| Save itinerary | 1.77 | 3.70 |
| Read full itinerary | 2.07 | 3.66 |
| List summaries | 1.76 | 3.54 |
| Upload and optimize image | 92.54 | 163.53 |
| Retrieve photo bytes | 11.15 | 28.32 |
| Concurrent mixed operations | 9.78 | 12.58 |

Uploads were the slowest measured operation. Their timing includes Pillow processing and writing the image and thumbnail, so the run does not isolate database write time. The pool peaked at five checked-out connections and finished with zero. A separate batch of 10 concurrent reads peaked at 377,438 bytes of traced Python allocations. This is not process RSS and excludes native memory. Measurements are local observations and do not establish production latency or capacity. Trip history still requires production authentication, per-user authorization and key management before public exposure.

## Checks

From `backend`, run:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m pip check
```

`app/main.py` assembles the application, `app/api/` owns HTTP routing, and `app/core/` owns configuration, error responses and request logging. `app/travel/` contains the travel schemas, normalization, and cross-field rules. `app/ai/` contains the provider and diagnostic. `app/itinerary/` contains the prompt, response contract, and proposed generation profiles. Tests use local ASGI requests and mocked Gemini HTTP requests and need no credentials or external services.

## Frontend

The Next.js App Router frontend lives under `frontend/` and connects to FastAPI through a loopback server-side BFF (`/api/bff/*`) so `ITINERARY_ACCESS_KEY` and manual gallery access keys remain off the browser. See [frontend/README.md](frontend/README.md) and [docs/frontend-security-architecture.md](docs/frontend-security-architecture.md) for local Windows PowerShell setup, security boundaries, and known gallery limitations.

```powershell
Set-Location 'D:\Smart-itinerary\frontend'
npm ci
Copy-Item .env.example .env.local -Force
# Set ITINERARY_ACCESS_KEY (matching backend/.env) and a >= 32-char BFF_GALLERY_SECRET in .env.local
npm run build
npm run start
```

Before running frontend checks in Windows PowerShell:

```powershell
Set-Location 'D:\Smart-itinerary\frontend'
npm run typecheck
npm run lint
npm run test:unit
npm run build
npm run test:e2e
```

