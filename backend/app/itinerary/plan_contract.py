from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.images.schemas import ImagesPerSite, RetrievedImage
from app.itinerary.persistence import SavedTrip
from app.itinerary.service import GeneratedItinerary
from app.travel.schemas import TravelRequirementsInput


class PlanRequest(TravelRequirementsInput):
    images_per_site: ImagesPerSite = 4


class StageTiming(BaseModel):
    stage: Literal[
        "generation_and_validation",
        "save_itinerary",
        "find_photographs",
        "save_photograph_references",
    ]
    duration_ms: float
    status: Literal["completed", "partial", "failed"]


class PlanWarning(BaseModel):
    code: Literal["itinerary_save_failed", "image_lookup_incomplete", "image_reference_save_failed"]
    message: str


class PlanResponse(GeneratedItinerary):
    schema_version: Literal["1.0"] = "1.0"
    outcome: Literal["draft", "clarification_required", "infeasible", "persistence_failed"]
    image_availability: Literal["complete", "partial", "unavailable", "not_applicable"] = (
        "not_applicable"
    )
    automatic_images: dict[str, RetrievedImage] = Field(default_factory=dict)
    missing_image_destination_ids: list[str] = Field(default_factory=list)
    manual_gallery_ids: dict[str, UUID] = Field(default_factory=dict)
    warnings: list[PlanWarning] = Field(default_factory=list)
    stages: list[StageTiming] = Field(default_factory=list)
    total_duration_ms: float
    replayed: bool = False

    def set_images(self, results: dict[str, RetrievedImage], images_per_site: int) -> None:
        self.automatic_images = results
        self.missing_image_destination_ids = [
            key for key, result in results.items() if result.status != "found"
        ]
        if not results:
            self.image_availability = "not_applicable"
        elif len(self.missing_image_destination_ids) == len(results):
            self.image_availability = "unavailable"
        elif self.missing_image_destination_ids or any(
            len(result.gallery) < images_per_site for result in results.values()
        ):
            self.image_availability = "partial"
        else:
            self.image_availability = "complete"

    def refresh_saved(self, saved: SavedTrip, images_per_site: int) -> None:
        """Use current authorized storage state while retaining the original attempt timings."""
        same_itinerary = self.itinerary == saved.draft.itinerary
        for field, value in saved.draft:
            if field != "request_id":
                setattr(self, field, value)
        self.manual_gallery_ids = saved.manual_gallery_ids
        results = {}
        for item in self.itinerary.destinations:
            if item.destination_type != "attraction":
                continue
            key = item.destination_id
            stored = saved.automatic_images.get(key)
            if stored is not None:
                results[key] = stored.model_copy(
                    update={"gallery": stored.gallery[:images_per_site]}
                )
            else:
                previous = self.automatic_images.get(key) if same_itinerary else None
                status = "missing" if previous and previous.status == "missing" else "unavailable"
                results[key] = RetrievedImage(destination_id=key, status=status)
        self.set_images(results, images_per_site)
