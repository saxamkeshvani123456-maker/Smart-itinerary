# Smart Itinerary engineering guide

Build a travel planner that captures user travel requirements and optional preferences, uses Gemini to generate itineraries, recognizes cities and attractions, and discovers relevant attractions automatically. It should determine trip length and schedule visits across days, retrieve authentic destination images, accept manual images when retrieval is unavailable, and validate and persist the itinerary.

## Scope

The current implementation scope is Phase 1.4, Itinerary Prompt Engineering and Structured Output Design. Phase 1.5 and later require explicit approval to begin. Budget features are excluded from all of Phase 1, including fields, schemas, expense calculations, pricing services, plans and optimization. Phase 1.4 covers prompt design, structured drafts, and recommended generation limits. A generation pipeline or endpoint, external destination and route lookup, image retrieval, persistence, and the frontend are outside this milestone.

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

- Build from `NormalizedTravelRequirements` with `app/itinerary/prompts.py`. Keep the `itinerary-v1.0.0` system instructions separate from untrusted JSON travel data. Increment the version when the instructions or output contract change.
- Prompt for mandatory requested visits, optional discoveries, a practical route, and realistic local-time schedules. Respect fixed dates and duration. Report material ambiguity or incompatible requirements. Keep travel estimates distinct from verified information.
- Use `ItineraryResult` for drafts, clarification questions, and infeasibility reasons. Use geographic image search hints without URLs. Treat schema compliance as structural validation. Validate real-world and request-specific assumptions in the generation milestone.
- Keep length-based itinerary limits separate from the existing Gemini diagnostic. See the [contract, proposed limits, and example](README.md#itinerary-prompt-and-draft-contract).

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
