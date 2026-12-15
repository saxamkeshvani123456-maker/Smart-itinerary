# Smart Itinerary

Smart Itinerary is an AI-powered travel planner in development. Phase 1.1 provides the FastAPI backend foundation. See the [roadmap](docs/roadmap.md) for the rest of Phase 1.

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
| `GET /docs` | Swagger UI |
| `GET /openapi.json` | OpenAPI document |

The server assigns an `X-Request-ID` to each response and includes the same identifier in JSON error bodies and request logs. Errors use an `error` object with a stable `code` and a safe `message`. Request logs include the HTTP method, route template where available, status and elapsed time. Exception messages, request bodies and query strings are kept out of these logs.

## Checks

From `backend`, run:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy
```

`app/main.py` assembles the application, `app/api/` owns HTTP endpoints and response models, and `app/core/` owns configuration, error responses and request logging. Add business logic in its own modules when its milestone begins.
