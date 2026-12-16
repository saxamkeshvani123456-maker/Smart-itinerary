from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from app.itinerary.schemas import ItineraryResult

ImageStatus = Literal["found", "missing", "unavailable"]
ImagesPerSite = Annotated[int, Field(ge=1, le=8, strict=True)]


class GalleryImage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image_url: HttpUrl | None = None
    thumbnail_url: HttpUrl | None = None
    provider: Literal["wikimedia_commons", "wikipedia"] | None = None
    image_title: str | None = None
    author: str | None = None
    attribution: str | None = None
    license_name: str | None = None
    license_url: HttpUrl | None = None
    source_page: HttpUrl | None = None
    file_page: HttpUrl | None = None
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    source: Literal["automatic", "manual"] = "automatic"


class RetrievedImage(GalleryImage):
    destination_id: str
    status: ImageStatus
    gallery: list[GalleryImage] = Field(default_factory=list)
    manual_gallery: list[GalleryImage] = Field(default_factory=list)


class ImageRetrievalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    itinerary: ItineraryResult
    images_per_site: ImagesPerSite = 4


class ImageRetrievalResponse(BaseModel):
    images: list[RetrievedImage]
