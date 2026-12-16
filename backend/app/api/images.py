from typing import Annotated

from fastapi import APIRouter, Body, Request

from app.images.schemas import ImageRetrievalRequest, ImageRetrievalResponse

router = APIRouter(prefix="/api/v1/itineraries", tags=["itinerary images"])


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
) -> ImageRetrievalResponse:
    service = request.app.state.image_service
    images = await service.retrieve_itinerary(body.itinerary, images_per_site=body.images_per_site)
    return ImageRetrievalResponse(images=images)
