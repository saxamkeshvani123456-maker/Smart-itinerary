from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from app.api.history_access import require_history
from app.api.images import itinerary_hash, local_store
from app.images.postgres import PostgresImageStore
from app.itinerary.persistence import SavedItineraries, SavedPage, SavedTrip

router = APIRouter(prefix="/api/v1/itineraries/saved", tags=["saved itineraries"])
History = Annotated[SavedItineraries, Depends(require_history)]


class GalleryAssociation(BaseModel):
    gallery_id: UUID


@router.get("")
async def list_saved(
    store: History,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> SavedPage:
    return await store.page(limit, offset)


@router.get("/{itinerary_id}")
async def get_saved(itinerary_id: UUID, store: History) -> SavedTrip:
    return await store.get(itinerary_id)


@router.delete("/{itinerary_id}", status_code=204)
async def delete_saved(itinerary_id: UUID, store: History) -> Response:
    await store.delete(itinerary_id)
    return Response(status_code=204)


@router.post(
    "/{itinerary_id}/galleries",
    status_code=204,
    max_body_size=4096,
    openapi_extra={"security": [{"ItineraryKey": [], "GalleryKey": []}]},
)
async def associate_gallery(
    request: Request,
    itinerary_id: UUID,
    body: GalleryAssociation,
) -> Response:
    store = require_history(request, request.headers.get("X-Itinerary-Key"))
    trip = await store.get(itinerary_id)
    images = local_store(request)
    if not isinstance(images, PostgresImageStore):
        raise HTTPException(409, "PostgreSQL manual image storage is required.")
    destination_id, fingerprint = await images.authorize(
        str(body.gallery_id), request.headers.get("X-Gallery-Key", "")
    )
    itinerary = trip.draft.itinerary
    if fingerprint != itinerary_hash(itinerary) or not any(
        item.destination_id == destination_id and item.destination_type == "attraction"
        for item in itinerary.destinations
    ):
        raise HTTPException(404, "Gallery not found.")
    await store.associate(itinerary_id, destination_id, body.gallery_id)
    return Response(status_code=204)
