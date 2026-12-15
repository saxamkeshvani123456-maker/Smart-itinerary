# Smart Itinerary engineering guide

Build a travel planner that captures user travel requirements and optional preferences, uses Gemini to generate itineraries, recognizes cities and attractions, and discovers relevant attractions automatically. It should determine trip length and schedule visits across days, retrieve authentic destination images, accept manual images when retrieval is unavailable, and validate and persist the itinerary.

## Scope

The current implementation scope is Phase 1.1, Backend Foundation. Phase 1.2 and later require explicit approval to begin. Budget features are excluded from all of Phase 1, including fields, schemas, expense calculations, pricing services, plans and optimization. Phase 1.1 also excludes database setup, travel and image models, Gemini, itinerary generation, image retrieval and upload, authentication, frontend, Docker, Redis and OR-Tools.

## Engineering rules

- Prefer Python 3.12 and use the project-local `backend/.venv` with a compatible installed interpreter. Keep project files and caches on the D drive where practical.
- Declare dependencies and tooling in `backend/pyproject.toml`. Use FastAPI, Uvicorn, Pydantic v2, Pydantic Settings, HTTPX, Pytest, Ruff and mypy as appropriate to the milestone.
- Keep HTTP endpoints, configuration, error handling and business logic separate. Add service or provider modules when their first use is implemented.
- Keep configuration environment-based. Never commit secrets or log request bodies, query strings or exception messages that may contain sensitive values.
- Keep public errors safe and consistent. Preserve request ID correlation in responses and structured logs.
- Verify behavior with Pytest and run Ruff lint and format checks and mypy before completing changes.

## Milestones

The [roadmap](docs/roadmap.md) defines the sequence.

1. 1.1 Backend foundation
2. 1.2 User input schemas and validation
3. 1.3 Gemini API integration
4. 1.4 Itinerary prompt engineering
5. 1.5 Itinerary generation and validation
6. 1.6 Automatic destination image retrieval
7. 1.7 Manual image management
8. 1.8 Data persistence
9. 1.9 Complete API integration
10. 1.10 Testing and optimization
