# Hotfix H2 Report — Deterministic Itinerary Self-Repair and Generation Reliability

## 1. Exact Observed Failure Sequence (`71edb046dea0424dbbd55e6f2aee5c15`)

Recovered directly from [smart-itinerary.log](file:///d:/Smart-itinerary/backend/logs/smart-itinerary.log):

1. **Initial Gemini Call (`attempts: 1`, `10,213.31 ms`)**: Returned `HTTP 200` (`gemini-3.5-flash-lite`, `1079` input / `1470` output / `2549` total tokens).
2. **Initial Validation**: Passed `requested_destinations = 1 / covered_destinations = 1`, `date_consistent = true`, `duration_consistent = true`, `schedule_conflicts = 0`, flagging only two `auto_correctable: true` internal errors:
   - `activity_duration` at `days[0].activities[0]`
   - `sightseeing_reference` at `days[2].activities[0].destination_id`
3. **Correction Attempt (`correction_count: 1`, `attempts: 2`, `4,483.68 ms`)**: Triggered because `repair_draft` could not resolve those two errors deterministically. With ~60+ seconds remaining in the shared deadline, Gemini returned upstream `HTTP 503` on the correction call and its single transient retry (`last_attempt_ms: 2582.93`).
4. **Final Failure Event**: Returned `HTTP 503`, `code: "ai_unavailable"`, `correction_state: "provider_ai_unavailable"`, `provider_attempt_count: 3`, `duration_ms: 14,733.78`.

*(Note: Reviewed H1 changes were checkpointed separately at commit `e682cc1a3932542990e79f5263964f0d4bc47a20` while keeping `frontend/next.config.ts` (`allowedDevOrigins`) and `.agents/` untouched.)*

---

## 2. Actual Provider Failure Classification

The failure was **`ai_unavailable` (`failure_kind: "upstream_http"`, `upstream_status: 503`)**, representing temporary Gemini upstream unavailability during the correction pass—**not** quota exhaustion (`429` / `ai_rate_limited`) and **not** a deadline timeout. Eliminating unnecessary correction calls on deterministically repairable drafts directly avoids this failure path.

---

## 3. Root Causes of the Two Validation Errors & Prior Repair Limitations

- **Why `activity_duration` occurred**: Gemini generated valid `estimated_start_time` / `estimated_end_time` (and any `ActivityTiming` offsets), while setting `estimated_duration_minutes` to a non-matching integer. `backend/app/itinerary/repairs.py` previously contained no duration reconciliation.
- **Why `sightseeing_reference` occurred**: On `days[2].activities[0].destination_id`, Gemini scheduled a `sightseeing` activity that was either unlinked (`null`) or linked to a parent `city`/`region` instead of a recognized `attraction`. Previously, `_link_sightseeing` in `repairs.py` stripped only `visit`/`explore` prefixes and required `location[0]` to be strictly inside `{recognized_name, city}` and every comma-part of `location` to appear verbatim in `city`/`region`/`country`—failing on phrasing like `"Morning tour of ..."`, neighborhood qualifiers (`"Amer Road, Jaipur"`), or scoped aliases (`"Amber Palace"` for `"Amer Fort"`).

---

## 4. Newly Implemented Repairs

All deterministic repairs execute via `repair_draft_with_telemetry` ([backend/app/itinerary/repairs.py](file:///d:/Smart-itinerary/backend/app/itinerary/repairs.py)) before `validate_itinerary` on **both** the initial draft and any corrected draft in [backend/app/itinerary/service.py](file:///d:/Smart-itinerary/backend/app/itinerary/service.py):

1. **`activity_duration` ([schedule.py](file:///d:/Smart-itinerary/backend/app/itinerary/schedule.py), [repairs.py](file:///d:/Smart-itinerary/backend/app/itinerary/repairs.py))**: Reuses shared `initial_utc_offset` and `resolve_activity_elapsed` interval logic to update `estimated_duration_minutes` for same-day, explicit `ActivityTiming` overnight (`end_day_offset`), and UTC-offset-aware activities when `elapsed > 0` and timing is valid.
2. **`sightseeing_reference` ([provenance.py](file:///d:/Smart-itinerary/backend/app/itinerary/provenance.py), [repairs.py](file:///d:/Smart-itinerary/backend/app/itinerary/repairs.py))**: Expands unambiguous attraction matching using common sightseeing prefixes, parenthetical stripping, validated requested aliases, and scoped Jaipur fort aliases (`AMER_FORT_NAMES`), while enforcing parent-city/region compatibility, non-conflicting itinerary geography, city confirmation when `city` is known, and strict `len(candidates) == 1` uniqueness.
3. **`activity_id` ([repairs.py](file:///d:/Smart-itinerary/backend/app/itinerary/repairs.py))**: Normalizes `activity_id` to `d{day_number}-a{position}` if out of sequence.
4. **`route_anchor` ([provenance.py](file:///d:/Smart-itinerary/backend/app/itinerary/provenance.py), [repairs.py](file:///d:/Smart-itinerary/backend/app/itinerary/repairs.py))**: Normalizes `trip_overview.starting_location` / `ending_location` to the authoritative requested label only when `labels_connected` agrees and one label is a redundant/prefix form of the other with the same primary term.
5. **Derived Dates (`overview_start_date`, `overview_end_date`, `daily_date`)**: Populates missing (`None`) overview or day calendar dates from confirmed `requirements.start_date` / `end_date` only when duration matches and zero existing non-null dates contradict the derived sequence.
6. **`overnight_count`**: Updates `trip_overview.overnight_stays` to match days having `overnight_location` only when no missing-overnight, last-day-overnight, or transit-night conflicts exist.
7. **Sanitized Repair Telemetry ([service.py](file:///d:/Smart-itinerary/backend/app/itinerary/service.py))**: Logs `itinerary_deterministic_repairs` (`request_id`, `pass`, `repair_count`, `repairs: [{repair_type, path}]` up to 24 entries) without logging raw user text or drafts.

---

## 5. Safety & Correctness Guarantees

- Ambiguous/missing timing (e.g., `22:00`–`06:00` with `timing=None`), `invalid_timing` on non-transportation, `activity_outside_trip`, or non-positive elapsed times are never repaired or guessed.
- Ambiguous attractions (`len(candidates) > 1`), mismatched city/location references, and unknown/uncertain destinations are never linked; mandatory destinations are never fabricated or dropped.
- Contradictory calendar dates, missing lodging nights, missing return legs, and overlapping non-rest activities remain flagged by `validate_itinerary`.
- All repairs are idempotent (`repair_draft_with_telemetry` returns zero repairs on a second pass) and leave all existing valid evaluation cases completely unchanged.
- No validation rules, Gemini model names, timeouts, or retry caps were relaxed or increased.

---

## 6. Regression Test Results (`D:\Smart-itinerary\backend`)

| Check | Result | Details |
| --- | --- | --- |
| `.\.venv\Scripts\python.exe -m ruff check .` | **Passed** (`0`) | `All checks passed!` |
| `.\.venv\Scripts\python.exe -m ruff format --check .` | **Passed** (`0`) | `80 files already formatted` |
| `.\.venv\Scripts\python.exe -m mypy` | **Passed** (`0`) | `Success: no issues found in 77 source files` |
| `.\.venv\Scripts\python.exe -m pip check` | **Passed** (`0`) | `No broken requirements found.` |
| `.\.venv\Scripts\python.exe -m pytest -rs` | **309 passed, 10 skipped** (`47.26s`) | Added 4 comprehensive tests in `test_itinerary_generation.py` covering all duration, timezone, sightseeing ambiguity/mismatch, bookkeeping, idempotency, existing fixtures, `71edb046`-style 0-correction pass, and `503` after correction; the 10 skips remain the unprovisioned `*_test` PostgreSQL DB tests |

No API schemas (`openapi.json`) or frontend files changed in H2.

---

## 7. Remaining Unrepairable Error Categories & Recommendations for H3

- **Unrepairable by design (require correction or failure handling)**: `mandatory_visit_missing`, `required_stop_unscheduled`, `destination_label_unresolved`, `route_discontinuity`, `return_leg_missing`, non-rest `activity_overlap` / `activity_order`, `overnight_missing` / `overnight_location`, `accommodation_preference`, `night_travel`, `daily_driving_limit`, `financial_content`, `booking_claim`, `ambiguous sightseeing_reference`, and `ambiguous overnight timing without ActivityTiming`.
- **H3 Recommendations**:
  1. Monitor `itinerary_deterministic_repairs` vs. `itinerary_generation_failed` events across live runs to confirm whether deterministic repairs drop semantic correction invocations as expected.
  2. If `503 ai_unavailable` persists on legitimate multi-day correction passes, evaluate separating transient `ai_unavailable` backoff/retry handling or decoupling schema-repair from semantic-correction budgets under an approved reliability phase.
  3. Provision an isolated `smart_itinerary_test` PostgreSQL database with `CREATEDB` role grants so the remaining 10 DB integration tests run locally.
