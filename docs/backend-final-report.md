# Smart Itinerary backend handover

## Readiness and architecture

Phase 1 is complete for local development and frontend contract integration. FastAPI provides input normalization, Gemini planning, deterministic validation, bounded retries and correction, and Wikimedia discovery with multiple photos per attraction. The unified workflow saves validated drafts before enrichment when trip history is authorized. It returns usable drafts when photos are unavailable. PostgreSQL stores itinerary snapshots and automatic image metadata in JSONB and manual photo originals and thumbnails in BYTEA. Itinerary generation and image discovery run outside database transactions. The Windows selector loop, existing Alembic revision 1803_saved_itineraries, SQLite migration tool and backups remain available.

The [frontend integration guide](frontend-integration.md) documents endpoint access, requests, response structures, errors, replay keys and timing. The main paths are `/api/v1/travel-requirements/validate`, `/api/v1/itineraries/plan`, `/api/v1/itineraries/generate`, `/api/v1/itineraries/images`, `/api/v1/itineraries/saved`, and the manual gallery routes.

## Findings and fixes

- **Replay consistency:** Keyed replay formerly checked existence but returned cached photo metadata and links. It now reads the current owner-scoped snapshot and gallery associations together. Replay never calls Gemini or Wikimedia. Deletion still returns HTTP 404. Original stage warnings and timings describe the original attempt, which may differ from current image availability.
- **Meal audit:** The earlier Jaipur warning suggests a meal window was spanned without an explicit meal activity. The supplied observation alone cannot establish whether a real break was available. The rule now recognizes a free gap of at least 30 minutes within the meal window and the active day span. It still flags packed windows and does not infer gaps across unresolved overnight or cross-zone clocks. Warnings do not add meals or trigger corrections. Representative short, medium and long fixtures also exercise route continuity, lodging, mandatory visits, mixed destinations, ambiguity, duration, and cross-zone schedules.
- **Photo audit:** Wikimedia filenames often contain underscores. Splitting at those boundaries restores title evidence when descriptions are sparse while retaining geographic checks. Attribution joining now avoids doubled separator punctuation and repeated credit text. Automatic gallery ranking and geographic/format checks, SHA1 deduplication, batch reads, publisher metadata, partial success and cache failure policies are preserved. Metadata relevance is not visual verification of the place.
- **AI and serialization audit:** No evidence justified changing Gemini settings, token ceilings, corrections or planning instructions. Structured schema instructions stay intact. The normalized provider JSON now omits layout whitespace; fixture content and prompt version `itinerary-v1.5.0` are unchanged. Planning passes the already validated request subtype to generation rather than serializing and validating it again. Across 1, 5 and 14 day fixtures the user-message JSON shrank from 339/394/395 to 315/367/368 bytes (about 7%). These are byte counts, excluding system instructions and the response schema. Token and external latency improvements were not measured.
- **Security review:** Request sizes remain bounded, SQLAlchemy parameterizes values, manual uploads retain format and decompression checks, and loopback and ownership gates remain in place. OpenAPI describes both access keys where required. New tests cover request size, replay refresh and deletion. Existing tests cover unauthorized access, secret handling, cancellation, pool recovery, and URL filtering.

## Verification

**295 passed, zero failed and zero skipped**, with all PostgreSQL integration tests using an isolated local PostgreSQL 18.7 instance. Migration, upload and workflow tests used only synthetic data and mocked Gemini/Wikimedia. The new planning matrix includes one day, multiple attractions, multiple cities, mixed inputs, automatic duration, fixed dates, one-way/round-trip, overnight and international UTC offsets, ambiguous and infeasible requests, and the 14-day boundary. Ruff check, Ruff format check, mypy, pip check and Git diff whitespace check passed.

## Local performance measurements

Windows 11, Python 3.14.4, PostgreSQL 18.7. Times are median / p95 milliseconds for one run, not deployment targets.

| Workload | Samples | Median / p95 (ms) |
| --- | ---: | ---: |
| Mocked generation endpoint | 24 | 1.53 / 1.90 |
| Mocked plan endpoint | 24 | 1.74 / 2.22 |
| Plan work after generation | 24 | 0.19 / 0.26 |
| Mocked plans, batches of 8 | 24 | 10.87 / 13.20 |
| Deterministic checks, 1 / 5 / 14 days | 60 each | 0.19 / 0.57; 0.39 / 0.73; 0.87 / 2.53 |
| JSON serialization, 1 / 5 / 14 days | 60 each | 0.01 / 0.01; 0.01 / 0.02; 0.02 / 0.02 |
| Photo optimization, 1920 × 1280 JPEG | 12 | 79.42 / 101.78 |
| Warm automatic image cache | 50 | 0.02 / 0.02 |
| PostgreSQL save / retrieve / history page | 24 each | 1.53 / 4.38; 1.54 / 4.17; 1.48 / 3.56 |
| Photo optimize and PostgreSQL write | 24 | 92.00 / 221.82 |
| PostgreSQL photo retrieval | 24 | 17.55 / 35.97 |
| PostgreSQL mixed operations, batches of 10 | 72 | 7.81 / 12.53 |

One mocked provider request served the cold photo lookup and all 50 warm cache reads. The database benchmark used a 1,805,096-byte source JPEG and a five-connection pool. It peaked at five checkouts and finished with zero. The 14-day response serialization peaked at 24,618 bytes of traced Python allocations. Ten concurrent database retrievals peaked at 369,012 traced bytes. These memory figures exclude native allocations and process RSS. Image optimization was the largest measured local CPU operation. The supplied 43.69-second live example spent 41.60 seconds in generation and validation, with 3,863 reported tokens. No new live provider calls were made for this phase.

Run local checks from `backend`. Use the [isolated PostgreSQL setup](../README.md#database-regression-and-benchmark) before the full suite and database benchmark.

```powershell
Set-Location 'D:\Smart-itinerary\backend'
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe tests/db_benchmark.py --samples 24 --concurrency 10
.\.venv\Scripts\python.exe -m pytest tests/test_plan.py -k measure -s
.\.venv\Scripts\python.exe tests/backend_audit.py
```

## Local startup and one-generation smoke test

Use the existing private database, Gemini and itinerary key configuration. Run these in a backend PowerShell window. A database already at revision 1803 requires no migration.

```powershell
Set-Location 'D:\Smart-itinerary\backend'
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m app
```

Run the next commands in a second window when live provider requests are authorized. One plan calls Gemini within its existing request bounds. The replay and saved read make no new provider calls. Use the existing [manual photo workflow](frontend-integration.md#responses-and-recovery) for upload, thumbnail and association smoke tests without regenerating the trip.

```powershell
$base = 'http://127.0.0.1:8000'
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/api/v1/status/database"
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
$planUrl = "$base/api/v1/itineraries/plan"
$plan = Invoke-RestMethod -Method Post -Uri $planUrl -Headers $headers -ContentType 'application/json' -Body $body -TimeoutSec 150
$plan | Select-Object itinerary_id, outcome, image_availability, stages, warnings
if ($plan.itinerary_id) {
    $replay = Invoke-RestMethod -Method Post -Uri $planUrl -Headers $headers -ContentType 'application/json' -Body $body -TimeoutSec 30
    if (-not $replay.replayed -or $replay.itinerary_id -ne $plan.itinerary_id) { throw 'Replay verification failed.' }
    Invoke-RestMethod -Uri "$base/api/v1/itineraries/saved/$($plan.itinerary_id)" -Headers $headers |
        Select-Object itinerary_id, trip_title, modified_at
}
```

## Phase 1.10 Jaipur smoke hotfix

The live diagnostic confirmed that the linked Amer Fort record failed the name or geography check. The first draft passed schema and internal checks. The attempted correction then hit the existing 75-second deadline. The sanitized diagnostic did not retain the provider's recognized name or geographic fields, so the exact discrepancy remains unknown.

A mocked draft reproduces the old false rejection when Amer Fort was requested and Amber Fort was returned. [Incredible India](https://www.incredibleindia.gov.in/en/rajasthan/jaipur/amber-fort) confirms Amer Fort, Amber Fort and Amber Palace refer to the Jaipur attraction. The backend now accepts those exact alternatives with independently reported Jaipur geography and consistent qualifiers. This does not infer aliases for other places or bypass mandatory sightseeing checks. Prompt version `itinerary-v1.5.1` explicitly separates the verbatim original label from recognition fields.

The default deadlines are unchanged. A correction is skipped when less than 20% of the shared deadline remains, with the minimum capped at 15 seconds. An insufficient budget returns `itinerary_timeout` with an explanatory message and any prior validation report. A correction that starts still runs under the existing shared deadline and retry limit.

Restart the backend and run the one-generation smoke above with a fresh idempotency key. Expect two covered destinations, two scheduled mandatory attractions, zero schedule conflicts and a saved ID when trip history is enabled. A correction count of zero confirms no correction was needed for that run. The replay and saved read do not call Gemini again.

## Remaining limitations

- Local shared keys are not production user authentication. Add per-user authorization, supported key rotation, and origin controls before exposing any browser or public service. Do not embed shared secrets in frontend code.
- Idempotency is process-local and expires. Multiple workers, restart and expiry can allow a new provider operation.
- Geography, route estimates, opening hours, travel availability, accommodation and nuanced natural-language preferences still need human or independent verification. Gallery availability depends on external provider metadata.
- Default automated tests use isolated schemas. This phase's disposable PostgreSQL cluster was stopped and cleaned up. Older stopped test directories may remain in the virtual environment from earlier runs. Review provenance and stopped state before removing them. Preserve the active PostgreSQL data directory, unidentified directories and SQLite backups.
