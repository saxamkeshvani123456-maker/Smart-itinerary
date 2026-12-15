# Smart Itinerary

Smart Itinerary is an AI-powered travel planner in development. Phase 1.4 defines the itinerary prompt and structured draft contract on top of the Gemini provider and travel input validator. See the [roadmap](docs/roadmap.md) for the rest of Phase 1.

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
| `GET /docs` | Swagger UI |
| `GET /openapi.json` | OpenAPI document |

The server assigns an `X-Request-ID` to each response and includes the same identifier in JSON error bodies and request logs. Errors use an `error` object with a stable `code` and a safe `message`. Request logs include the HTTP method, route template where available, status and elapsed time. Exception messages, request bodies and query strings are kept out of these logs.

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

The application retries rate limits, timeouts, transient network failures, and HTTP 500, 502, 503, and 504 responses. It uses randomized exponential backoff and respects `Retry-After` or Google RPC retry hints when supplied. If the suggested delay will not fit in the remaining deadline, the provider returns the failure without retrying. The SDK is limited to one attempt per call. Authentication, model and request errors, safety blocks, and invalid structured responses are terminal.

Structured events record the request ID where available, configured model, final outcome, upstream HTTP status when known, attempts, elapsed time, and reported token counts. Events omit keys, prompts, private instructions, and raw responses. Provider account access and model availability depend on the configured key and can be checked with the manual diagnostic. The offline test suite does not verify live provider access.

## Itinerary prompt and draft contract

`app/itinerary/prompts.py` builds `itinerary-v1.0.0` from ten reusable sections covering core planning, destination recognition, attraction discovery, dates and duration, routing, daily schedules, accommodation, preferences, structured output, and accuracy. Keep the version with evaluation fixtures and increment it when instructions or the response contract change. The builder takes the existing `NormalizedTravelRequirements` and returns trusted system instructions and a separate JSON user message. Untrusted destination labels and free text stay in that message. The model can use their travel intent within the planning rules. Treat the prompt boundary as a safeguard and validate model output separately.

Requested attractions are mandatory visits, requested cities and regions are required stops, and discovered attractions are optional. The prompt asks the model to preserve input labels, distinguish likely aliases from genuinely different places, group nearby visits, and report location uncertainty. Significant ambiguity produces a focused clarification question. If time is short, drop optional discoveries first. A plan that still cannot satisfy mandatory constraints produces an infeasible result.

Fixed dates and inclusive duration from Phase 1.2 constrain the plan. If duration is unspecified, the prompt asks for a recommendation based on destinations, travel, sightseeing, breaks, and lodging. With a single fixed date, the other dates must follow from that anchor and the proposed duration. Without any fixed date, days are numbered and all calendar dates stay null. Route instructions account for the origin, any stated destination order or endpoint, and the return leg of a round trip. Times, routes and travel durations are estimates. The prompt requires conflicts, uncertainty, and assumptions to be stated and treats lodging and special instructions as qualitative travel requirements.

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

The output uses non-recursive objects and arrays, enums, explicit nulls, and simple JSON Schema constraints. The mocked SDK test checks that the existing adapter submits the full schema as `responseJsonSchema` and parses the documented example as a typed result. Gemini supports a subset of JSON Schema and can reject schemas that exceed its complexity limits. The status and reference checks, strict typing, and local time checks are enforced in Pydantic after decoding. [Gemini structured output schema guidance](https://aistudio.google.com/docs/structured-output?generate-content=true#json-schema-support)

### Proposed limits for Phase 1.5

These profiles are starting points for future itinerary generation. They size the response for the expected length of the schedule and leave room for metadata and reasoning. They are separate from the working diagnostic settings and are not connected to the adapter yet.

| Known duration | Output token cap | Per-attempt timeout | Overall deadline | Extra retries |
| --- | ---: | ---: | ---: | ---: |
| 1–3 days | 4,096 | 25 s | 35 s | 1 |
| 4–7 days | 8,192 | 45 s | 60 s | 1 |
| 8–14 days or duration still unknown | 16,384 | 70 s | 90 s | 1 |

An unknown duration selects a bounded allowance and leaves the actual duration for the model to recommend. Known trips longer than 14 days have no single-call profile. Phase 1.5 should consider bounded segments or request a narrower plan. Keep retries inside the overall deadline and tune these starting limits from measured usage, latency, and truncation.

Before wiring generation, add semantic checks against the original request for mandatory visits, dates and duration, route endpoints, applicable ordering, and overlaps including time-zone changes. Evaluate representative model results with approval to use live quota. Schema compliance does not confirm that a route, schedule, availability claim, or place recognition is correct. This milestone uses offline examples and transport mocks for the new itinerary contract.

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
