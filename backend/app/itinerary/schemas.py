import re
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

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
        raise PydanticCustomError("itinerary_local_time", "Use local time in HH:MM format.")
    return value


def validate_search_text(value: str) -> str:
    if not value.strip() or re.search(
        r"://|\bwww\.|\b(?:https?|ftp|file|data):|(?:^|\s)//",
        value,
        re.IGNORECASE,
    ):
        raise PydanticCustomError(
            "itinerary_image_hint", "Use geographic search terms without a URL."
        )
    return value


def _request_ref(value: object) -> object:
    if isinstance(value, str) and re.fullmatch(r"req-[1-9][0-9]*", value.strip()):
        return value.strip()
    return value


LocalTime = Annotated[str, AfterValidator(_local_time)]
SearchText = Annotated[str, AfterValidator(validate_search_text)]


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


class DestinationDetails(ItineraryModel):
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
    request_ref: Annotated[
        str | None,
        BeforeValidator(_request_ref),
        Field(description="Server-issued reference for a requested destination."),
    ] = None


class Destination(DestinationDetails):
    image_search: ImageSearchHint | None

    @model_validator(mode="after")
    def check_source(self) -> Self:
        if self.request_ref is not None:
            # The application independently checks the binding before accepting metadata.
            return self
        if self.source == "requested":
            if not self.original_destination or not self.original_destination.strip():
                raise PydanticCustomError(
                    "itinerary_destination_source",
                    "A requested destination requires its original label.",
                    {"path": ["original_destination"]},
                )
            if not self.mandatory:
                raise PydanticCustomError(
                    "itinerary_destination_source",
                    "Requested destinations are mandatory.",
                    {"path": ["mandatory"]},
                )
        elif self.original_destination is not None or self.mandatory:
            raise PydanticCustomError(
                "itinerary_destination_source",
                "A discovered attraction must be optional and have no original label.",
            )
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
                raise PydanticCustomError(
                    "itinerary_status_shape",
                    "A draft requires a trip overview and at least one day.",
                    {"path": ["trip_overview" if self.trip_overview is None else "days"]},
                )
        elif self.trip_overview is not None or self.days:
            raise PydanticCustomError(
                "itinerary_status_shape",
                "A blocked result cannot contain an overview or days.",
                {"path": ["trip_overview" if self.trip_overview is not None else "days"]},
            )

        if bool(self.clarification_questions) != (self.planning_status == "clarification_required"):
            raise PydanticCustomError(
                "itinerary_status_shape",
                "Clarification questions are required only for clarification results.",
                {"path": ["clarification_questions"]},
            )
        if bool(self.infeasibility_reasons) != (self.planning_status == "infeasible"):
            raise PydanticCustomError(
                "itinerary_status_shape",
                "Infeasibility reasons are required only for infeasible results.",
                {"path": ["infeasibility_reasons"]},
            )
        return self

    @model_validator(mode="after")
    def check_identifiers(self) -> Self:
        destinations = {item.destination_id: item for item in self.destinations}
        if len(destinations) != len(self.destinations) or any(
            not key.strip() for key in destinations
        ):
            raise PydanticCustomError(
                "itinerary_destination_id",
                "Destination IDs must be unique and non-empty.",
                {"path": ["destinations"]},
            )
        attraction_ids = {
            key for key, item in destinations.items() if item.destination_type == "attraction"
        }
        for index, item in enumerate(self.destinations):
            if item.image_search is not None and item.destination_type != "attraction":
                raise PydanticCustomError(
                    "itinerary_image_hint",
                    "Only an attraction can include image search information.",
                    {"path": ["destinations", index, "image_search"]},
                )
            if any(
                key not in attraction_ids or key == item.destination_id
                for key in item.associated_attraction_ids
            ):
                raise PydanticCustomError(
                    "itinerary_destination_reference",
                    "Associated attraction IDs must refer to other attractions.",
                    {"path": ["destinations", index, "associated_attraction_ids"]},
                )
        for position, day in enumerate(self.days, start=1):
            if day.day_number != position:
                raise PydanticCustomError(
                    "itinerary_day_sequence",
                    "Days must be consecutive starting at one.",
                    {"path": ["days", position - 1, "day_number"]},
                )
            for index, activity in enumerate(day.activities):
                if (
                    activity.destination_id is not None
                    and activity.destination_id not in destinations
                ):
                    raise PydanticCustomError(
                        "itinerary_destination_reference",
                        "Activity destination IDs must refer to listed destinations.",
                        {"path": ["days", position - 1, "activities", index, "destination_id"]},
                    )
        return self
