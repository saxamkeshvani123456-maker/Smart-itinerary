# Hotfix H1 Report — Generation Failure Diagnostics and Observability

## 1. Root Cause of the Observability Problem

During manual testing, the frontend returned `HTTP 502`, `itinerary_validation_failed`, `Request ID: e3d037a351bb43568364a929be1aeb37`. Investigation established three compounding gaps that hid why generation failed:

1. **No disk log persistence & pre-persistence failure**: FastAPI (`app/__main__.py`) and Next.js (`next start`) wrote exclusively to stdout/stderr of the active terminal processes. Because `502 itinerary_validation_failed` occurs in `app/itinerary/service.py` before `save_itinerary` runs, nothing is stored in PostgreSQL, and historical terminal output from external shell sessions cannot be inspected once scrolled or closed.
2. **Backend error handler emitted no failure log**: `handle_generation_error` (`backend/app/api/itineraries.py`) serialized `generation` (`provider_attempt_count`, `correction_count`, `token_usage`) and `validation.errors` into the HTTP response body, but never logged a structured failure event. Stdout contained only `ai_generation` (token/latency summary) and `http_request` (`status: 502`).
3. **Frontend discarded `502` diagnostics**: `interpretPlanningResponse` (`frontend/src/components/generation/planning.ts`) only parsed `issues` when `status === 422`, dropping `generation` and `validation` metadata from `502` responses and showing generic recovery copy.

---

## 2. Exact Implementation Changes

### Backend
- [backend/app/api/itineraries.py](file:///d:/Smart-itinerary/backend/app/api/itineraries.py): Added `_log_generation_failure` inside `handle_generation_error` (covering both `POST /api/v1/itineraries/generate` and `POST /api/v1/itineraries/plan`, since `PlanService.plan` re-raises `ItineraryGenerationError`). Logs one sanitized `itinerary_generation_failed` JSON record per failed request, validates path segments via `_SAFE_PATH_SEGMENT`, omits raw user inputs/prompts/drafts/messages, and wraps logging in `try/except Exception` so logging failures never disrupt API responses.
- [backend/app/itinerary/service.py](file:///d:/Smart-itinerary/backend/app/itinerary/service.py): Extended `ItineraryGenerationError` with an internal `correction_state` attribute populated across validation failures (`non_draft_status`, `schema_correction_consumed_budget`, `semantic_correction_still_invalid`, `non_correctable_issues`, `retry_budget_exhausted`, `correction_not_attempted`), timeouts (`deadline_budget_insufficient`, `generation_deadline_elapsed`), and provider failures (`provider_<code_>`).
- [backend/app/core/config.py](file:///d:/Smart-itinerary/backend/app/core/config.py): Added optional `APP_` settings `log_file_path`, `log_max_bytes` (`5 MiB` default, `1 KiB`–`100 MiB`), and `log_backup_count` (`3` default, `1`–`20`).
- [backend/app/core/logging.py](file:///d:/Smart-itinerary/backend/app/core/logging.py): Added stdlib `configure_logging` using `StreamHandler` plus optional `RotatingFileHandler`, deduplicating handlers across repeated `create_app()` calls and catching `OSError`/`ValueError` safely with a stderr warning.
- [backend/app/__main__.py](file:///d:/Smart-itinerary/backend/app/__main__.py) and [backend/app/main.py](file:///d:/Smart-itinerary/backend/app/main.py): Wired `configure_logging` at startup and app creation while keeping `propagate` intact during pytest runs.
- [backend/.gitignore](file:///d:/Smart-itinerary/backend/.gitignore) and [backend/.env.example](file:///d:/Smart-itinerary/backend/.env.example): Added `logs/` + `*.log` ignores and documented optional rotating log settings.

### Frontend
- [frontend/src/components/generation/planning.ts](file:///d:/Smart-itinerary/frontend/src/components/generation/planning.ts): Added `PlanningDiagnostics`, `PlanningValidationIssue`, `readGenerationDiagnostics`, and `sanitizeStoredDiagnostics` using generated `@/lib/api/types` (`ItineraryErrorResponse`, `GenerationMetadata`, `ItineraryValidationReport`) with strict regex/type sanitization. Preserves `diagnostics` across `502` responses and `sessionStorage` reloads while keeping `error.issues` strictly scoped to HTTP `422` user-input validation errors.
- [frontend/src/components/generation/generation-screen.tsx](file:///d:/Smart-itinerary/frontend/src/components/generation/generation-screen.tsx): Updated `describeErrorTitle` and `describeError` to distinguish user-input errors (`400`/`422`), AI consistency failures (`502 itinerary_validation_failed`, without blaming the traveller), unreadable AI responses (`502`), local configuration gaps (`503 *_not_configured`/`bff_config_error`), transient provider unavailability (`503`), and timeouts (`504`). Added a collapsed-by-default `"Technical details"` `<details>` panel showing safe error code, HTTP status, model, attempt count, correction count, issue categories, and sanitized issue codes/paths only when present. Passes `setServerIssues` only on `422`.

---

## 3. Sanitized Example Failure Event

```json
{
  "timestamp": "2026-12-17T13:10:00.000000+00:00",
  "level": "ERROR",
  "event": "itinerary_generation_failed",
  "request_id": "a1b2c3d4e5f647890123456789abcdef",
  "route": "/api/v1/itineraries/plan",
  "code": "itinerary_validation_failed",
  "http_status": 502,
  "correction_state": "semantic_correction_still_invalid",
  "prompt_version": "itinerary-v1.5.1",
  "model": "gemini-3.5-flash-lite",
  "duration_ms": 14820.42,
  "provider_attempt_count": 2,
  "correction_count": 1,
  "token_usage": {
    "input_tokens": 2900,
    "output_tokens": 2100,
    "total_tokens": 5000
  },
  "token_usage_complete": true,
  "structured_output_failure_count": 0,
  "validation_error_count": 1,
  "validation_issues": [
    {
      "code": "traveller_count",
      "area": "request",
      "path": ["trip_overview", "traveller_count"],
      "auto_correctable": true
    }
  ],
  "validation_metrics": {
    "requested_destinations": 1,
    "covered_destinations": 1,
    "recognized_mandatory_attractions": 1,
    "scheduled_mandatory_attractions": 1,
    "date_consistent": true,
    "duration_consistent": true,
    "schedule_conflicts": 0
  }
}
```

---

## 4. Improved Frontend Error Handling

- **HTTP `422` (`validation_error`, `itinerary_duration_unsupported`)**: Displays `"Requirements need review"`, preserves field-level `error.issues`, and forwards those field issues back to `/plan` or `/plan/preferences` when editing.
- **HTTP `502` (`itinerary_validation_failed`)**: Displays `"Draft consistency check failed"` and clarifies that the traveller's inputs were accepted while the AI draft failed internal route, date, or schedule consistency checks; keeps `error.issues` empty so planner form fields are never flagged erroneously.
- **HTTP `503` / `504` / Other `502`**: Distinguishes configuration errors (`*_not_configured`, `bff_config_error`), transient unavailability, unreadable responses, and timeouts, while preserving `Check My Trips`, `Retry this submission` (for eligible 502/503/uncertain states), and `Edit` links.
- **Expandable Technical Details**: Collapsed by default inside `RecoveryPanel`; renders only observed safe fields (never fabricates missing counts and never renders upstream exception messages or raw validation messages).

---

## 5. Logging Configuration

Configured via `backend/.env` (optional; defaults keep console logging unchanged):

- `APP_LOG_LEVEL=INFO`
- `APP_LOG_FILE_PATH=logs/smart-itinerary.log` (gitignored under `backend/logs/`; disabled when unset or blank)
- `APP_LOG_MAX_BYTES=5242880` (`5 MiB` per file before rotation; bounded `1024`–`104857600`)
- `APP_LOG_BACKUP_COUNT=3` (maximum 4 files / `~20 MiB` at defaults; bounded `1`–`20`)

Invalid paths (e.g., null bytes or existing directories) emit a stderr warning and leave console logging and HTTP error responses unaffected.

---

## 6. Correction Pipeline Findings (Recommendations Only; Unchanged)

Inspection of `app/itinerary/service.py`, `app/itinerary/validation.py`, `app/itinerary/schedule.py`, and `app/itinerary/repairs.py` identified the following limitations:

1. **Shared schema + semantic correction allowance**: `service.py` enforces `max_attempts = 2 + profile.max_retries` (`3` calls) and sets `correction_count = 1` in `correct()`. If the initial Gemini output triggers `_schema_correction_prompt`, `correction_count` becomes `1`, blocking any subsequent semantic `_correction_prompt` pass (`correction_count == 0` guard) even when remaining validation errors are `auto_correctable=True`.
2. **Deadline budget exhaustion on short trips**: `minimum = min(15.0, deadline_seconds * 0.2)` reserves 15 seconds on 75s short profiles (`attempt_timeout_seconds = 60s`). If the first pass (or transient retry) consumes ~60s, remaining time drops below 15s and aborts with `504 itinerary_timeout` (`CorrectionBudgetExhausted`).
3. **Auto-correctability**: All errors in `validation.py` and `schedule.py` default to `auto_correctable=True` except `duration_unsupported` when `requirements.trip_duration_days is None`. However, non-draft responses (`clarification_required`, `infeasible`) skip semantic correction (`draft.planning_status == "draft"` guard), so incidental errors like `requested_destination_missing` or `financial_content` on a blocked response fail with `502`.
4. **Deterministic repair candidates (`repairs.py`)**: `repair_draft` currently resolves only unambiguous sightseeing `destination_id` links and single 1-activity rest overlaps. Purely deterministic bookkeeping mismatches—such as `trip_overview.overnight_stays` (`overnight_count`), `days[i].date` (`daily_date`), sequential `activity_id` labels (`d{day}-a{pos}`), or `trip_overview` endpoint label normalization when `_connected` holds—still trigger a full Gemini correction round-trip or `502` when correction budget is consumed.
5. **Correction prompt communication**: `_correction_prompt` provides structured `issues[:24]`, `"destination_requests"`, `"requirements"`, and `"previous_draft"` cleanly, but errors past index 24 are truncated silently.

---

## 7. Regression Test Results

### Backend (`D:\Smart-itinerary\backend`)
- `.\.venv\Scripts\python.exe -m pytest -rs`: **305 passed, 10 skipped** (`27.74s`).
  - Added `test_failed_generation_emits_sanitized_structured_log_and_resists_log_errors` (`test_itinerary_generation.py`), `test_plan_validation_failure_logs_sanitized_failure_event_once` (`test_plan.py`), and `test_optional_rotating_file_logging_rotates_and_handles_invalid_path` (`test_config.py`).
  - The 10 skips remain the PostgreSQL `*_test` database integration tests (local role lacks `CREATEDB`).
- `.\.venv\Scripts\python.exe -m ruff check .`: Passed (`All checks passed!`).
- `.\.venv\Scripts\python.exe -m ruff format --check .`: Passed (`80 files already formatted`).
- `.\.venv\Scripts\python.exe -m mypy`: Passed (`Success: no issues found in 77 source files`).
- `.\.venv\Scripts\python.exe -m pip check`: Passed (`No broken requirements found.`).

### Frontend (`D:\Smart-itinerary\frontend`, Playwright run on isolated port `3001`)
- `npm run typecheck`: Passed (`0`).
- `npm run lint`: Passed (`0`).
- `npm run test:unit`: **66 passed** (`9` files, `0` skipped; added `502` diagnostics sanitization and `sessionStorage` reload test in `planning.test.ts`).
- `npm run build`: Passed (`0`, Next.js `16.5.3` Turbopack).
- `npm run test:e2e`: **70 passed** (`1.9m`, `0` failed, `0` skipped; added `502 itinerary_validation_failed` UI + `"Technical details"` + non-leakage test in `generation.spec.ts`).

---

## 8. Remaining Generation Reliability Concerns

- Single-attempt semantic correction still leaves complex multi-day schedules vulnerable to `502` if a schema repair already ran or if two consecutive AI passes disagree on schedule/route constraints.
- Deterministic bookkeeping mismatches (`overnight_count`, `daily_date`, positional `activity_id`) still consume the scarce Gemini correction budget.
- Existing running terminal instances launched prior to this hotfix will only emit `itinerary_generation_failed` and write to `APP_LOG_FILE_PATH` once restarted with the updated code and optional `.env` settings.

---

## 9. Recommended Next Steps

1. Review the H1 diff and enable `APP_LOG_FILE_PATH=logs/smart-itinerary.log` in `backend/.env` if persistent local failure logs are desired when restarting FastAPI.
2. In a separate approved Phase 2 / follow-up PR, expand deterministic repairs in `backend/app/itinerary/repairs.py` for `overnight_count`, positional `activity_id`, and derived `daily_date` normalization before spending a Gemini correction pass.
3. Evaluate decoupling schema-repair budget from semantic-correction budget once telemetry from `itinerary_generation_failed` accumulates.
