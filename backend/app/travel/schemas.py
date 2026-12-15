import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints
from pydantic_core import PydanticCustomError

from app.travel.normalization import blank_to_none, trim_text

TripType = Literal["round_trip", "one_way"]
Accommodation = Literal["auto", "standard", "affordable", "luxury", "hostel", "resort"]
Location = Annotated[
    str, StringConstraints(strict=True, min_length=1, max_length=200), BeforeValidator(trim_text)
]
AvoidPreference = Annotated[
    str, StringConstraints(strict=True, max_length=200), BeforeValidator(trim_text)
]
Instructions = Annotated[str, StringConstraints(strict=True, max_length=4000)]
PositiveDays = Annotated[int, Field(strict=True, ge=1)]


def validate_iso_date(value: object) -> object:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise PydanticCustomError("invalid_iso_date", "Enter a valid date in YYYY-MM-DD format.")


IsoDate = Annotated[date, BeforeValidator(validate_iso_date)]


class TravelRequirementsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    starting_location: Annotated[Location, Field(description="Location the trip starts from.")]
    destinations: Annotated[
        list[Location],
        Field(
            min_length=1,
            max_length=50,
            description="Ordered names of cities, attractions, or both. Include any qualifiers.",
        ),
    ]
    traveller_count: Annotated[int, Field(strict=True, ge=1, le=100)]
    start_date: Annotated[IsoDate | None, BeforeValidator(blank_to_none)] = None
    end_date: Annotated[IsoDate | None, BeforeValidator(blank_to_none)] = None
    trip_duration_days: Annotated[
        PositiveDays | None,
        BeforeValidator(blank_to_none),
        Field(description="Inclusive number of calendar days, if known."),
    ] = None
    trip_type: Annotated[TripType | None, BeforeValidator(blank_to_none)] = None
    ending_location: Annotated[Location | None, BeforeValidator(blank_to_none)] = None
    accommodation: Annotated[Accommodation | None, BeforeValidator(blank_to_none)] = None
    avoid_preferences: Annotated[
        Annotated[list[AvoidPreference], Field(max_length=30)] | None,
        BeforeValidator(blank_to_none),
    ] = None
    special_instructions: Annotated[
        Instructions | None,
        BeforeValidator(blank_to_none),
        Field(description="Free text preserved for later planning."),
    ] = None


class NormalizedTravelRequirements(BaseModel):
    starting_location: str
    destinations: list[str]
    traveller_count: int
    start_date: date | None
    end_date: date | None
    trip_duration_days: int | None
    trip_type: TripType
    ending_location: str | None
    accommodation: Accommodation
    avoid_preferences: list[str]
    special_instructions: str | None


class AppliedDefaults(BaseModel):
    start_date: None = None
    end_date: None = None
    trip_duration_days: None = None
    trip_type: Literal["round_trip"] = "round_trip"
    ending_location: str | None = None
    accommodation: Literal["auto"] = "auto"
    avoid_preferences: list[str] = Field(default_factory=list)
    special_instructions: None = None


class DerivedValues(BaseModel):
    start_date: date | None = None
    end_date: date | None = None
    trip_duration_days: int | None = None


class ValidationWarning(BaseModel):
    field: Literal["destinations", "avoid_preferences"]
    code: Literal["duplicates_removed", "blank_or_duplicate_preferences_removed"]
    message: str


class TravelValidationResult(BaseModel):
    normalized_requirements: NormalizedTravelRequirements
    applied_defaults: AppliedDefaults = Field(description="Only defaults that were applied.")
    derived_values: DerivedValues = Field(description="Only values calculated from user input.")
    warnings: list[ValidationWarning]
