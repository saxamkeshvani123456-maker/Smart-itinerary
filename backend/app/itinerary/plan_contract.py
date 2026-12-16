from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.images.schemas import ImagesPerSite, RetrievedImage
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
