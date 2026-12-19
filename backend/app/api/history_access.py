from hashlib import sha256
from hmac import compare_digest
from typing import Annotated

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader

from app.db.database import Database, DatabaseUnavailable
from app.itinerary.persistence import SavedItineraries

HistoryKey = Annotated[
    str | None,
    Security(APIKeyHeader(name="X-Itinerary-Key", scheme_name="ItineraryKey", auto_error=False)),
]
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def local_history_owner(request: Request, key: str | None, *, optional: bool = False) -> str | None:
    owner: str | None = getattr(request.app.state, "history_owner", None)
    if (
        owner is None
        or request.client is None
        or request.client.host not in LOOPBACK
        or request.url.hostname not in LOOPBACK
        or any(header in request.headers for header in ("forwarded", "x-forwarded-for"))
    ):
        if optional:
            return None
        raise HTTPException(404, "Trip history is unavailable.")
    if not key or not compare_digest(sha256(key.encode()).hexdigest(), owner):
        raise HTTPException(403, "Trip-history authorization is required.")
    return owner


def history_store(
    request: Request, key: str | None, *, optional: bool = False
) -> SavedItineraries | None:
    owner = local_history_owner(request, key, optional=optional)
    if owner is None:
        return None
    database: Database | None = getattr(request.app.state, "database", None)
    if database is None:
        raise DatabaseUnavailable
    return SavedItineraries(database, owner)


def require_history(request: Request, key: HistoryKey) -> SavedItineraries:
    store = history_store(request, key)
    assert store is not None
    return store
