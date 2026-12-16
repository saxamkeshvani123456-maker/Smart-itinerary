# Frontend integration guide

Use the OpenAPI schema at `/openapi.json` and local Swagger at `/docs`. The default origin is `http://127.0.0.1:8000`.

## Endpoint reference

`I` means `X-Itinerary-Key` and `G` means `X-Gallery-Key`. Paths are relative to the API origin.

| Method and path | Access | Result |
| --- | --- | --- |
| `GET /health` | None | Process liveness |
| `GET /api/v1/status` | None | App name, version and environment |
| `GET /api/v1/status/database` | None | PostgreSQL connectivity |
| `GET /docs`, `GET /openapi.json` | None | Swagger and contract |
| `POST /api/v1/travel-requirements/validate` | None | Normalized requirements, defaults, derived values and warnings |
| `POST /api/v1/itineraries/generate` | I when history is enabled | Validated draft or blocked outcome, optional saved ID |
| `POST /api/v1/itineraries/plan` | I when history is enabled or with an idempotency key | Versioned planning response |
| `POST /api/v1/itineraries/images` | I with `itinerary_id`, G with `gallery_id` | Image response containing a list of destination results |
| `GET /api/v1/itineraries/saved` | I | Summary `items` and `next_offset`. Limit 1–50 (default 20), offset 0–10,000. |
| `GET /api/v1/itineraries/saved/{itinerary_id}` | I | Full saved trip and gallery metadata |
| `DELETE /api/v1/itineraries/saved/{itinerary_id}` | I | 204. Removes the trip, image references and links. Independent manual galleries remain. |
| `POST /api/v1/itineraries/saved/{itinerary_id}/galleries` | I and G | 204. Associates an existing matching gallery. |
| `POST /api/v1/itineraries/images/manual/galleries` | Loopback development | 201 with `gallery_id` and `access_key` |
| `POST /api/v1/itineraries/images/manual/{gallery_id}` | G | 201 with `image_id` |
| `GET /api/v1/itineraries/images/manual/{gallery_id}/{image_id}/{variant}` | G | JPEG bytes for `file` or `thumbnail` |
| `DELETE /api/v1/itineraries/images/manual/{gallery_id}/{image_id}` | G | 204 |

## Travel request

```json
{"starting_location":"Jaipur, Rajasthan, India","destinations":["Hawa Mahal, Jaipur, Rajasthan, India","Amer Fort, Jaipur, Rajasthan, India"],"traveller_count":2,"trip_duration_days":2,"images_per_site":4}
```

The same flat object works for generation and validation after removing `images_per_site`.

| Field | Rule |
| --- | --- |
| `starting_location` | Required, 1–200 characters |
| `destinations` | Required ordered list of 1–50 labels, each 1–200 characters |
| `traveller_count` | Required integer 1–100 |
| `start_date`, `end_date` | Optional ISO calendar dates. Duration is inclusive. |
| `trip_duration_days` | Optional positive integer. Generation supports 14 days or fewer. |
| `trip_type` | Optional `round_trip` (default) or `one_way` |
| `ending_location` | Optional text up to 200 characters |
| `accommodation` | Optional `auto`, `standard`, `affordable`, `luxury`, `hostel` or `resort` |
| `avoid_preferences` | Optional list of up to 30 entries, each at most 200 characters |
| `special_instructions` | Optional text up to 4,000 characters |
| `images_per_site` | Optional integer 1–8 on planning and image retrieval, default 4 |

Unknown fields are rejected. Keep destination qualifiers and order. Render applied defaults and derived values separately from explicit user choices.

## Responses and recovery

- **Plan:** `schema_version`, `request_id`, optional `itinerary_id`, `outcome`, `itinerary`, `normalized_requirements`, `generation`, `validation`, `data_limitations`, `automatic_images`, `manual_gallery_ids`, `image_availability`, `missing_image_destination_ids`, `warnings`, `stages`, `total_duration_ms`, and `replayed`. The draft contains the overview, destinations, daily activities, lodging and transport. `clarification_required` and `infeasible` return HTTP 200 with `clarification_questions` or `infeasibility_reasons` instead of a saved draft.
- **Saved trip:** `itinerary_id`, `trip_title`, `prompt_version`, `created_at`, `modified_at`, `schema_version`, `original_requirements`, full `draft`, `automatic_images` and `manual_gallery_ids`. Saved reads are database only. Use `data_limitations` to distinguish travel estimates from verified facts.
- **Galleries:** The plan and saved responses key automatic results by destination ID. The image endpoint returns `{images:[...]}`. Each result has `destination_id`, `status` (`found`, `missing`, `unavailable`), legacy cover fields, `gallery` and `manual_gallery`. Gallery entries carry `source`, display/thumbnail URLs, title, author, attribution, license, source/file pages and dimensions. Preserve credit and links when displaying an automatic photo.
- **Partial results:** `complete` means every attraction reached the requested photo count; `partial` means some photos were found; `unavailable` means none were found; `not_applicable` means no enrichment was needed. Keep the draft visible. Retry via POST `/api/v1/itineraries/images?itinerary_id=<uuid>` with the itinerary key and body `{"itinerary": <returned itinerary>, "images_per_site": 4}`. Omit the ID for unsaved drafts. Recovery does not call Gemini. Previously saved valid images survive a transient failure.
- **Manual uploads:** Create a gallery with `{"itinerary": <returned itinerary>, "destination_id": "<attraction-id>"}`. Guard the returned key. Upload JPEG, PNG or WebP as multipart field `photograph` (5 MiB max, eight per gallery). File and thumbnail reads require G. Associate the gallery with a saved itinerary using both keys and `{"gallery_id":"<uuid>"}`. Compose via the image route with both query IDs and both headers. A normal browser image element cannot send G.

## Errors, request IDs and loading

Read `X-Request-ID` for troubleshooting. Errors usually return `{error:{code,message},request_id}`; validation responses can add `issues`. The planning 503 with outcome `persistence_failed` instead returns a draft and warnings. The save may have committed without confirmation. Check history before starting another plan.

| HTTP | Handling |
| --- | --- |
| 400 / 422 | Check field validation, supported duration, and provider safety errors. |
| 403 / 404 | Access denied, local gate disabled, or object missing or not owned. |
| 409 | Idempotency input conflict, gallery association conflict, or gallery capacity. |
| 413 / 415 | Reduce body/upload size or send a supported media type. |
| 500 | Unexpected failure; retain the request ID. |
| 502 | Provider output or deterministic itinerary validation failed. |
| 503 | Provider/database unavailable, idempotency capacity reached, or draft save not confirmed. |
| 504 | `ai_timeout` or `itinerary_timeout`. Use the sanitized stage to guide retries. |

Create one `Idempotency-Key` per authorized action and reuse it with identical input. Keys are bounded to 32 entries and 15 minutes per process. Changed input returns 409 `idempotency_conflict`. Saved replays refresh stored itinerary and gallery data without providers. Deleted saved trips return 404. Warnings, timings, and validation describe the original attempt. Restarts, expiry, and multiple workers limit deduplication.

Use a pending state while planning. `stages` is a final timing breakdown, with generation and validation combined. There is no progress stream. Allow for the configured generation budget (default up to 180 seconds), photo budget (default 25 seconds), and two persistence stages (up to 15 seconds each). The plan body limit is 256 KiB.

## Local integration and CORS

Use same-origin Swagger for local integration. Another browser port is another origin. No permissive CORS configuration is enabled. Do not put the shared itinerary key, gallery keys, or provider credentials into browser frontend code. Any future remote integration needs user-scoped backend authentication and an explicit origin policy. See the [readiness report and smoke test](backend-final-report.md) and [Jaipur example](../README.md#jaipur-live-test-in-powershell).
