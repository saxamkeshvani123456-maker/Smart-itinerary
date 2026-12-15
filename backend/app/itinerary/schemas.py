import re
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.travel.schemas import Accommodation, TripType

PlanningStatus = Literal["draft", "clarification_required", "infeasible"]
DestinationType = Literal["city", "region", "attraction", "unknown"]
ActivityType = Literal[
    "sightseeing", "transportation", "meal", "rest", "check_in", "checkout", "leisure"
]
DayType = Literal["travel", "sightseeing", "mixed", "rest"]
PositiveInt = Annotated[int, Field(ge=1)]


def _local_time(value: str) -> str:
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("Use local time in HH:MM format.")
    return value


def _search_text(value: str) -> str:
    if not value.strip() or re.search(r"://|\bwww\.|\bdata:|^\s*//", value, re.IGNORECASE):
        raise ValueError("Use geographic search terms without a URL.")
    return value


LocalTime = Annotated[str, AfterValidator(_local_time)]
SearchText = Annotated[str, AfterValidator(_search_text)]


class ItineraryModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class TripOverview(ItineraryModel):
    starting_location: str
    ending_location: str
    trip_type: TripType
    traveller_count: PositiveInt
    duration_days: Annotated[PositiveInt, Field(description="Recommended or fixed inclusive days.")]
    overnight_stays: Annotated[int, Field(ge=0)]
    start_date: date | None
    end_date: date | None
    transportation_modes: list[str]
    ordered_regions: Annotated[list[str], Field(description="Cities or regions in visiting order.")]


class ImageSearchHint(ItineraryModel):
    attraction_name: str
    city: str
    region: str | None
    country: str
    query: Annotated[
        SearchText, Field(description="Concise geographic search terms without a URL.")
    ]


class Destination(ItineraryModel):
    destination_id: str
    original_destination: Annotated[
        str | None, Field(description="Original input label, or null for a discovered destination.")
    ]
    recognized_name: str | None
    destination_type: DestinationType
    city: str | None
    region: str | None
    country: str | None
    source: Literal["requested", "discovered"]
    mandatory: bool
    associated_attraction_ids: list[str]
    uncertainty: str | None
    image_search: ImageSearchHint | None
    request_ref: Annotated[
        str | None, Field(description="Server-issued reference for a requested destination.")
    ] = None

    @model_validator(mode="after")
    def check_source(self) -> Self:
        if self.request_ref is not None:
            # The application independently checks the binding before accepting metadata.
            return self
        if self.source == "requested":
            if not self.original_destination or not self.original_destination.strip():
                raise ValueError("A requested destination requires its original label.")
            if not self.mandatory:
                raise ValueError("Requested destinations are mandatory.")
        elif self.original_destination is not None or self.mandatory:
            raise ValueError("A discovered attraction must be optional and have no original label.")
        return self


class ActivityTiming(ItineraryModel):
    end_day_offset: Annotated[
        int, Field(ge=-1, le=2, description="Arrival's local day relative to departure day.")
    ]
    start_utc_offset_minutes: Annotated[int, Field(ge=-720, le=840)]
    end_utc_offset_minutes: Annotated[int, Field(ge=-720, le=840)]


class Activity(ItineraryModel):
    activity_id: Annotated[
        str, Field(description="Normalized by the application from its position.")
    ]
    activity_type: ActivityType
    name: str
    description: str
    location: str
    estimated_start_time: Annotated[LocalTime, Field(description="Estimated local HH:MM.")]
    estimated_end_time: Annotated[LocalTime, Field(description="Estimated local HH:MM.")]
    estimated_duration_minutes: PositiveInt
    mandatory: bool
    destination_id: str | None
    assumptions: list[str]
    timing: Annotated[
        ActivityTiming | None,
        Field(description="Supply for overnight or time-zone-changing transportation."),
    ] = None


class AccommodationPlan(ItineraryModel):
    preference: Accommodation
    area: str | None
    requirements: list[str]


class ItineraryDay(ItineraryModel):
    day_number: PositiveInt
    date: date | None
    title: str
    day_type: DayType
    starting_location: str
    ending_location: str
    activities: list[Activity]
    transportation_suggestions: list[str]
    overnight_location: str | None
    accommodation: AccommodationPlan | None
    warnings: list[str]

    @model_validator(mode="after")
    def assign_activity_ids(self) -> Self:
        self.activities = [
            activity.model_copy(update={"activity_id": f"d{self.day_number}-a{position}"})
            for position, activity in enumerate(self.activities, start=1)
        ]
        return self


class ItineraryResult(ItineraryModel):
    """A draft or a reason why a draft could not be supplied."""

    planning_status: PlanningStatus
    trip_title: str
    trip_summary: str
    planning_assumptions: list[str]
    warnings: list[str]
    clarification_questions: list[str]
    infeasibility_reasons: list[str]
    trip_overview: TripOverview | None
    destinations: list[Destination]
    days: list[ItineraryDay]

    @model_validator(mode="after")
    def require_status_specific_fields(self) -> Self:
        if self.planning_status == "draft":
            if self.trip_overview is None or not self.days:
                raise ValueError("A draft requires a trip overview and at least one day.")
        elif self.trip_overview is not None or self.days:
            raise ValueError("A blocked result cannot contain an overview or days.")

        if bool(self.clarification_questions) != (self.planning_status == "clarification_required"):
            raise ValueError("Clarification questions are required only for clarification results.")
        if bool(self.infeasibility_reasons) != (self.planning_status == "infeasible"):
            raise ValueError("Infeasibility reasons are required only for infeasible results.")
        return self

    @model_validator(mode="after")
    def check_identifiers(self) -> Self:
        destinations = {item.destination_id: item for item in self.destinations}
        if len(destinations) != len(self.destinations) or any(
            not key.strip() for key in destinations
        ):
            raise ValueError("Destination IDs must be unique and non-empty.")
        attraction_ids = {
            key for key, item in destinations.items() if item.destination_type == "attraction"
        }
        for item in self.destinations:
            if item.image_search is not None and item.destination_type != "attraction":
                raise ValueError("Only an attraction can include image search information.")
            if any(
                key not in attraction_ids or key == item.destination_id
                for key in item.associated_attraction_ids
            ):
                raise ValueError("Associated attraction IDs must refer to other attractions.")
        for position, day in enumerate(self.days, start=1):
            if day.day_number != position:
                raise ValueError("Days must be consecutive starting at one.")
            if any(
                activity.destination_id is not None and activity.destination_id not in destinations
                for activity in day.activities
            ):
                raise ValueError("Activity destination IDs must refer to listed destinations.")
        return self
