# Phase 1 roadmap

Smart Itinerary turns travel requirements and optional preferences into a validated daily itinerary, supported by authentic destination images. Budget management and budget optimization are outside Phase 1.

| Milestone | Deliverable | State |
| --- | --- | --- |
| 1.1 Backend foundation | FastAPI scaffold, environment configuration, health and status routes, OpenAPI, request IDs, structured logs, error handling and quality checks | Complete |
| 1.2 User input intelligence and validation | Validate required and optional inputs, preserve destination order, and report applied defaults, date derivations and safe field errors | Complete |
| 1.3 Gemini API integration | Async Gemini provider, structured response validation, bounded retries, token metadata, and a local diagnostic | Complete with offline verification |
| 1.4 Itinerary prompt engineering and structured output | Versioned planning prompts, typed draft and blocked results, image search hints, and bounded generation profiles | Complete with offline verification |
| 1.5 Itinerary generation and validation | Generate itineraries, determine trip duration and daily schedules, then validate the results | Planned |
| 1.6 Automatic destination image retrieval | Retrieve authentic destination and attraction images with source attribution | Planned |
| 1.7 Manual image management | Support manual image uploads and replacement when retrieval is unavailable | Planned |
| 1.8 Data persistence | Store and retrieve validated itineraries and image references | Planned |
| 1.9 Complete API integration | Connect input, generation, validation, images and persistence through the API | Planned |
| 1.10 Testing and optimization | Verify the full workflow and improve its reliability and performance | Planned |

Phase 1.2 exposes `POST /api/v1/travel-requirements/validate`. The [travel input contract](../README.md#travel-requirements) defines the final fields, limits, default and derivation rules, and request and response examples. The [local verification commands](../README.md#checks) cover validation and the Phase 1.1 endpoints.

Phase 1.3 provides a typed provider that can consume those normalized requirements. The [Gemini integration guide](../README.md#gemini-integration) documents the SDK, model configuration, retry policy, and authorized live diagnostic. The [local checks](../README.md#checks) cover Gemini behavior with mocked HTTP calls.

Phase 1.4 uses the normalized requirements to build `itinerary-v1.0.0`. The [draft contract and proposed limits](../README.md#itinerary-prompt-and-draft-contract) cover destination recognition, mandatory visits, duration planning, uncertainty, and structured responses. The [example itinerary](itinerary-example.json) is validated in the offline suite. Live itinerary evaluation and request-specific validation belong to Phase 1.5.
