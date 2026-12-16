from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Request,
    Security,
)
from fastapi.responses import Response
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.api.history_access import HistoryKey, require_history
from app.images.manual import MAX_UPLOAD_BYTES
from app.images.postgres import AsyncSQLiteImageStore, PostgresImageStore
from app.images.schemas import ImageRetrievalRequest, ImageRetrievalResponse
from app.itinerary.schemas import ItineraryResult

ManualImageStore = AsyncSQLiteImageStore | PostgresImageStore

router = APIRouter(prefix="/api/v1/itineraries", tags=["itinerary images"])


gallery_key = APIKeyHeader(name="X-Gallery-Key", scheme_name="GalleryKey", auto_error=False)
GalleryKey = Annotated[str | None, Security(gallery_key)]


class GalleryRequest(BaseModel):
    itinerary: ItineraryResult
    destination_id: str = Field(min_length=1, max_length=200)


class GalleryAccess(BaseModel):
    gallery_id: UUID
    access_key: str


class UploadResult(BaseModel):
    image_id: UUID


def local_store(request: Request) -> ManualImageStore:
    store: ManualImageStore | None = request.app.state.manual_image_store
    loopback = {"127.0.0.1", "::1", "localhost"}
    if (
        store is None
        or request.client is None
        or request.client.host not in loopback
        or request.url.hostname not in loopback
        or any(name in request.headers for name in ("forwarded", "x-forwarded-for"))
    ):
        raise HTTPException(404, "Gallery not found.")
    return store


Store = Annotated[ManualImageStore, Depends(local_store)]


def itinerary_hash(itinerary: ItineraryResult) -> str:
    return sha256(itinerary.model_dump_json().encode()).hexdigest()


@router.post(
    "/images",
    response_model=ImageRetrievalResponse,
    summary="Retrieve primary photographs for itinerary attractions",
    description=(
        "Searches Wikimedia Commons and then Wikipedia for licensed attraction photographs. "
        "Each attraction receives a found, missing, or unavailable status."
    ),
    max_body_size=2 * 1024 * 1024,
)
async def retrieve_itinerary_images(
    request: Request,
    body: Annotated[ImageRetrievalRequest, Body()],
    key: GalleryKey,
    history_key: HistoryKey,
    itinerary_id: UUID | None = None,
    gallery_id: UUID | None = None,
) -> ImageRetrievalResponse:
    history = require_history(request, history_key) if itinerary_id is not None else None
    trip = await history.get(itinerary_id) if history is not None and itinerary_id else None
    if trip is not None and trip.draft.itinerary != body.itinerary:
        raise HTTPException(404, "Itinerary not found.")
    if (
        trip is not None
        and gallery_id is not None
        and gallery_id not in trip.manual_gallery_ids.values()
    ):
        raise HTTPException(404, "Gallery not found.")
    destination_id = None
    manual = []
    if gallery_id is not None:
        store = local_store(request)
        destination_id, fingerprint = await store.authorize(str(gallery_id), key or "")
        if fingerprint != itinerary_hash(body.itinerary):
            raise HTTPException(404, "Gallery not found.")
        base_url = (
            str(
                request.url_for(
                    "get_manual_image", gallery_id=gallery_id, image_id=UUID(int=0), variant="file"
                )
            ).rsplit("/", 2)[0]
            + "/"
        )
        manual = await store.list(str(gallery_id), base_url)

    service = request.app.state.image_service
    images = await service.retrieve_itinerary(body.itinerary, images_per_site=body.images_per_site)
    if history is not None and itinerary_id is not None:
        await history.remember_images(itinerary_id, body.itinerary, images)
    for result in images:
        if result.destination_id == destination_id:
            result.manual_gallery = manual
            result.gallery.extend(manual)
    return ImageRetrievalResponse(images=images)


@router.post("/images/manual/galleries", status_code=201, max_body_size=2 * 1024 * 1024)
async def create_manual_gallery(body: GalleryRequest, store: Store) -> GalleryAccess:
    if not any(
        item.destination_id == body.destination_id and item.destination_type == "attraction"
        for item in body.itinerary.destinations
    ):
        raise HTTPException(404, "Attraction not found.")
    gallery_id, key = await store.create_gallery(
        body.destination_id, itinerary_hash(body.itinerary)
    )
    return GalleryAccess(gallery_id=UUID(gallery_id), access_key=key)


class PhotographParser(MultiPartParser):
    spool_max_size = MAX_UPLOAD_BYTES + 65536


@router.post(
    "/images/manual/{gallery_id}",
    status_code=201,
    max_body_size=PhotographParser.spool_max_size,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["photograph"],
                        "properties": {"photograph": {"type": "string", "format": "binary"}},
                    },
                }
            },
        }
    },
)
async def upload_manual_image(
    request: Request,
    gallery_id: UUID,
    store: Store,
    key: GalleryKey,
) -> UploadResult:
    destination_id, _ = await store.authorize(str(gallery_id), key or "")
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "multipart/form-data":
        raise HTTPException(415, "Use multipart/form-data.")
    try:
        form = await PhotographParser(
            request.headers, request.stream(), max_files=1, max_fields=0
        ).parse()
    except MultiPartException:
        raise HTTPException(422, "Invalid photograph upload.") from None
    try:
        photograph = form.get("photograph")
        if not isinstance(photograph, UploadFile):
            raise HTTPException(422, "A photograph is required.")
        raw = await photograph.read(MAX_UPLOAD_BYTES + 1)
    finally:
        await form.close()
    image_id = await store.upload(str(gallery_id), destination_id, raw)
    return UploadResult(image_id=UUID(image_id))


@router.get(
    "/images/manual/{gallery_id}/{image_id}/{variant}",
    responses={
        200: {"content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}}}
    },
)
async def get_manual_image(
    gallery_id: UUID,
    image_id: UUID,
    variant: Literal["file", "thumbnail"],
    store: Store,
    key: GalleryKey,
) -> Response:
    await store.authorize(str(gallery_id), key or "")
    stored = await store.get(str(gallery_id), str(image_id), variant == "thumbnail")
    if stored is None:
        raise HTTPException(404, "Image not found.")
    return Response(
        stored[0],
        media_type=stored[1],
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/images/manual/{gallery_id}/{image_id}", status_code=204)
async def delete_manual_image(
    gallery_id: UUID, image_id: UUID, store: Store, key: GalleryKey
) -> Response:
    await store.authorize(str(gallery_id), key or "")
    if not await store.delete(str(gallery_id), str(image_id)):
        raise HTTPException(404, "Image not found.")
    return Response(status_code=204)
