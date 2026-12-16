# Phase 1 roadmap

Smart Itinerary turns travel requirements and optional preferences into a validated daily itinerary, supported by authentic destination images. Budget management and budget optimization are outside Phase 1.

| Milestone | Deliverable | State |
| --- | --- | --- |
| 1.1 Backend foundation | FastAPI scaffold, environment configuration, health and status routes, OpenAPI, request IDs, structured logs, error handling and quality checks | Complete |
| 1.2 User input intelligence and validation | Validate required and optional inputs, preserve destination order, and report applied defaults, date derivations and safe field errors | Complete |
| 1.3 Gemini API integration | Async Gemini provider, structured response validation, bounded retries, token metadata, and a local diagnostic | Complete with offline verification |
| 1.4 Itinerary prompt engineering and structured output | Versioned planning prompts, typed draft and blocked results, image search hints, and bounded generation profiles | Complete with offline verification |
| 1.5 Itinerary generation, independent validation and quality evaluation | Generate a structured draft or planning outcome, check it against the normalized request, apply bounded correction, and evaluate representative cases | Complete with offline verification |
| 1.5.1 Destination provenance reliability | Bind requested destinations to server-issued references and reconcile unambiguous metadata before correction | Complete with offline verification |
| 1.5.2 Itinerary quality enhancement | Improve duration, discovery, routes, daily schedules and activity semantics, with offline quality signals | Complete with offline verification |
| 1.5.3 Structured output reliability | Distinguish JSON and schema failures, improve output instructions, and share the bounded correction across schema and itinerary issues | Complete with offline verification |
| 1.5.4 Deterministic metadata reliability | Reconcile unambiguous provenance and build image search hints before strict validation | Complete with offline verification |
| 1.6 Automatic destination image retrieval | Retrieve authentic destination and attraction images with source attribution | Complete with mocked verification |
| 1.7 Manual image management | Upload, retrieve and delete local attraction photographs stored as SQLite BLOBs | Complete |
| 1.8 Data persistence | Store and retrieve validated itineraries and image references | Planned |
| 1.8.1 PostgreSQL backend foundation | Async pooled sessions, connectivity diagnostics and Alembic setup | Complete |
| 1.8.2 Manual image storage migration | Move manual image storage to PostgreSQL with verified transfer and explicit cutover | Complete |
| 1.8.3 Saved itinerary persistence | Save validated snapshots, list and retrieve trip history, and associate image galleries in PostgreSQL | Complete |
| 1.8.4 Database reliability | PostgreSQL regression tests, concurrency and failure coverage, and a repeatable local benchmark | Complete |
| 1.9 Complete API integration | Unified planning, bounded photo discovery, recovery and local idempotency | Complete |
| 1.10 Testing and optimization | PostgreSQL workflow matrix, replay consistency, quality and image fixes, benchmarks and frontend handover | Complete |

Phase 1.2 exposes `POST /api/v1/travel-requirements/validate`. The [travel input contract](../README.md#travel-requirements) defines the final fields, limits, default and derivation rules, and request and response examples. The [local verification commands](../README.md#checks) cover validation and the Phase 1.1 endpoints.

Phase 1.3 provides a typed provider that can consume those normalized requirements. The [Gemini integration guide](../README.md#gemini-integration) documents the SDK, model configuration, retry policy, and authorized live diagnostic. The [local checks](../README.md#checks) cover Gemini behavior with mocked HTTP calls.

Phase 1.4 introduced the versioned prompt and [structured draft contract](../README.md#itinerary-prompt-and-draft-contract). The [example itinerary](itinerary-example.json) is validated in the offline suite.

Phase 1.5 exposes `POST /api/v1/itineraries/generate` with `itinerary-v1.1.0`, independent checks, and one correction within a shared deadline. See the [generation endpoint and limits](../README.md#itinerary-generation) and the [offline and authorized live evaluation commands](../README.md#quality-evaluation). Live model quality and external factual accuracy remain unverified for this milestone.

Phase 1.5.1 uses `itinerary-v1.2.0` to distinguish user-requested places from inferred parent cities and discovered attractions. See the [exact live replay command](../README.md#replay-the-mixed-destination-provenance-regression).

Phase 1.5.2 uses `itinerary-v1.3.0` and adds [quality evaluation](../README.md#quality-evaluation) for the reported mixed-destination schedule. Heuristics remain separate from hard validation. The reported live evaluation returned `ai_invalid_output`.

Phase 1.5.3 uses `itinerary-v1.4.0` and adds [sanitized diagnostics and bounded schema correction](../README.md#structured-output-diagnostics). A reported live evaluation failed on destination source and image search metadata.

Phase 1.5.4 uses `itinerary-v1.5.0` with [deterministic metadata preparation](../README.md#itinerary-prompt-and-draft-contract). Offline SDK fixtures reproduce the reported failure categories and repair the safe cases in one attempt. Live verification of this revision remains pending.

Phase 1.6 adds `POST /api/v1/itineraries/images`, which searches Wikimedia Commons and falls back to Wikipedia image discovery for licensed attraction photographs. Requests are asynchronous, bounded and cached; response statuses distinguish `found`, `missing`, and `unavailable`. Provider behavior is covered by mocked tests; no live Wikimedia requests are part of the test suite.
