# Smart Itinerary engineering guide

Build a travel planner that captures user travel requirements and optional preferences, uses Gemini to generate itineraries, recognizes cities and attractions, and discovers relevant attractions automatically. It should determine trip length and schedule visits across days, retrieve authentic destination images, accept manual images when retrieval is unavailable, and validate and persist the itinerary.

## Scope

Phase 1.10 completes backend testing and frontend integration documentation. Frontend implementation and production deployment require separate approval. Budget features are excluded from Phase 1.

## Travel input contract

- `POST /api/v1/travel-requirements/validate` requires `starting_location`, `destinations`, and `traveller_count`.
- The only optional fields are `start_date`, `end_date`, `trip_duration_days`, `trip_type`, `ending_location`, `accommodation`, `avoid_preferences`, and `special_instructions`. Preserve geographic labels and destination order, and reject unknown fields.
- Keep explicit preferences distinct from `applied_defaults` and `derived_values`. Preserve unspecified dates or duration when there is insufficient input, and use inclusive calendar days when deriving values.
- Return safe field paths and messages on HTTP 422 without echoing input. Keep detailed instructions out of logs. See the [README contract and examples](README.md#travel-requirements).

## Gemini integration

- Depend on the typed provider contract in `app/ai/provider.py`. Reuse Phase 1.2's normalized model when supplying travel requirements to future generation features.
- Use the official `google-genai` SDK, the FastAPI lifespan-managed Gemini adapter, and native JSON Schema output. Independently validate returned JSON with Pydantic. Keep and test the adapter's single bounded retry policy.
- Configure the API key, model, timeout, retries, and output token cap through Pydantic Settings. See the [configuration and diagnostic commands](README.md#gemini-integration). Keep raw upstream exceptions, prompts, responses, and credentials out of logs.
- Mock provider calls in tests. Never call Gemini during startup or health checks. Run the fixed live diagnostic only with credentials and explicit authorization.

## Itinerary prompt and structured drafts

- Build from `NormalizedTravelRequirements` with `app/itinerary/prompts.py`. Keep the `itinerary-v1.5.1` generation instructions separate from untrusted JSON travel data. Prepare destination metadata after JSON decoding and before strict schema validation. Server-issued references and normalized labels remain authoritative. Build image search hints in Python from available fields. Preserve mandatory visit checks and reject conflicting bindings.
- Keep output validation strict. Share one semantic correction across eligible schema and itinerary errors. Expose only sanitized error categories, known schema paths, and stable error codes.
- Report heuristic quality observations separately from independent validation errors. Keep optional discoveries optional, retain known mandatory visits, and preserve explicit timing constraints. Quality warnings do not trigger provider calls.
- Prompt for mandatory requested visits, optional discoveries, a practical route, and realistic local-time schedules. Respect fixed dates and duration. Report material ambiguity or incompatible requirements. Keep travel estimates distinct from verified information.
- Serve the existing input contract at `POST /api/v1/itineraries/generate`. Independently validate drafts against the normalized request. Track request compliance, internal consistency, and external verification separately. Image search hints use geographic text without URLs.
- Keep itinerary limits separate from the diagnostic. Allow at most one correction and one shared transient retry under the generation deadline. Never return a draft known to fail required checks. See the [endpoint, limits, and example](README.md#itinerary-generation).
- Run the [offline quality evaluation](README.md#quality-evaluation) for representative fixtures. Live case evaluation requires explicit authorization and configured credentials.

## Image retrieval

- Use `app/images/` as an independent asynchronous Wikimedia Commons and Wikipedia discovery service. It consumes existing itinerary attraction metadata and server-generated image hints; it never calls Gemini.
- Keep provider requests bounded by concurrency, timeout, a single retry, duplicate request coalescing, and bounded TTL cache. Use a descriptive User-Agent.
- Accept only HTTPS Wikimedia image URLs and Wikimedia source/license URLs from provider responses. Require a relevant attraction and geographic match plus usable license metadata. Sanitize attribution and return `found`, `missing`, or `unavailable` per attraction.
- Expose image discovery at `POST /api/v1/itineraries/images`. Image retrieval failures do not modify or invalidate itinerary results. Do not fetch caller-supplied URLs.

- Keep manual galleries scoped to a server-issued gallery ID, a per-gallery access key, and the supplied itinerary. Store optimized photographs and thumbnails as PostgreSQL BYTEA after verified cutover. Keep the SQLite source read-only during migration. Enable manual routes only in local development.

## PostgreSQL

- Use the lifespan-owned async SQLAlchemy and Psycopg pool and typed transaction context in `app/db/`. Keep credentials in environment settings and report failures without provider details.
- Manage PostgreSQL schema changes through Alembic. Run integration tests and benchmarks only against a dedicated loopback test database. Use the guarded test schema harness and synthetic data. See the [PostgreSQL setup](README.md#postgresql-foundation).

- Keep saved itinerary access local and require the trip-history key. Require the private gallery key as well when attaching an existing manual gallery. Keep external provider calls outside database transactions. Preserve standalone gallery data when removing an itinerary.

## Unified itinerary planning

- Use `POST /api/v1/itineraries/plan` to coordinate generation, validation, history and image services. Save valid drafts before enrichment and keep provider calls outside database transactions.
- Treat photo lookup and photo metadata failures as recoverable. Keep replay keys scoped to authorized local trip history and bounded per process. Report completed stage timings separately from live progress.
- On replay, read saved itinerary and gallery state through the existing owner-scoped PostgreSQL store. Keep original stage timings historical. Use the [frontend integration contract](docs/frontend-integration.md) and [final backend report](docs/backend-final-report.md) when changing client behavior.

## Engineering rules

- Prefer Python 3.12 and use the project-local `backend/.venv` with a compatible installed interpreter. Keep project files and caches on the D drive where practical.
- Declare dependencies and tooling in `backend/pyproject.toml`. Use FastAPI, Uvicorn, Pydantic v2, Pydantic Settings, HTTPX, Pytest, Ruff and mypy as appropriate to the milestone.
- Keep HTTP endpoints, configuration, error handling and business logic separate. Add service or provider modules when their first use is implemented.
- Keep configuration environment-based. Never commit secrets or log request bodies, query strings or exception messages that may contain sensitive values.
- Keep public errors safe and consistent. Preserve request ID correlation in responses and structured logs.
- Run the [local checks](README.md#checks) before completing changes, including Pytest, Ruff lint and format checks, mypy, and pip dependency validation.

## Milestones

The [roadmap](docs/roadmap.md) defines the sequence.

1. 1.1 Backend foundation
2. 1.2 User input intelligence and validation
3. 1.3 Gemini API integration
4. 1.4 Itinerary prompt engineering
5. 1.5 Itinerary generation and validation
6. 1.6 Automatic destination image retrieval
7. 1.7 Manual image management
8. 1.8 Data persistence
9. 1.9 Complete API integration
10. 1.10 Testing and optimization
 
 ## Token Efficiency

- Read only files relevant to the current task.
- Search for symbols before reading entire files.
- Avoid scanning the entire repository unnecessarily.
- Preserve existing architecture and API contracts.
- Make minimal, targeted changes.
- Avoid unnecessary dependencies and abstractions.
- Run targeted tests first, then broader tests when needed.
- Minimize paid AI provider calls during testing.
- Never repeat unsuccessful requests without diagnosis.
- Provide concise summaries of changes and test results.
- Do not sacrifice correctness or security to save tokens.