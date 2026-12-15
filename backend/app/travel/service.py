from app.travel.normalization import unique_nonempty
from app.travel.schemas import (
    AppliedDefaults,
    NormalizedTravelRequirements,
    TravelRequirementsInput,
    TravelValidationResult,
    ValidationWarning,
)
from app.travel.validation import derive_dates, validate_round_trip


def normalize_requirements(inputs: TravelRequirementsInput) -> TravelValidationResult:
    derived = derive_dates(inputs)
    defaults = AppliedDefaults()
    start_date = inputs.start_date or derived.start_date
    end_date = inputs.end_date or derived.end_date
    duration = inputs.trip_duration_days or derived.trip_duration_days
    if start_date is None:
        defaults.start_date = None
    if end_date is None:
        defaults.end_date = None
    if duration is None:
        defaults.trip_duration_days = None

    trip_type = inputs.trip_type or "round_trip"
    if inputs.trip_type is None:
        defaults.trip_type = "round_trip"
    ending_location = inputs.ending_location
    if ending_location is None:
        ending_location = inputs.starting_location if trip_type == "round_trip" else None
        defaults.ending_location = ending_location
    else:
        validate_round_trip(inputs.starting_location, ending_location, trip_type)

    accommodation = inputs.accommodation or "auto"
    if inputs.accommodation is None:
        defaults.accommodation = "auto"
    if inputs.avoid_preferences is None:
        defaults.avoid_preferences = []
    if inputs.special_instructions is None:
        defaults.special_instructions = None

    destinations = unique_nonempty(inputs.destinations)
    avoid_preferences = unique_nonempty(inputs.avoid_preferences or [])
    warnings: list[ValidationWarning] = []
    if len(destinations) < len(inputs.destinations):
        warnings.append(
            ValidationWarning(
                field="destinations",
                code="duplicates_removed",
                message="Exact duplicate destinations were removed.",
            )
        )
    if inputs.avoid_preferences is not None and len(avoid_preferences) < len(
        inputs.avoid_preferences
    ):
        warnings.append(
            ValidationWarning(
                field="avoid_preferences",
                code="blank_or_duplicate_preferences_removed",
                message="Blank or duplicate avoid preferences were removed.",
            )
        )

    return TravelValidationResult(
        normalized_requirements=NormalizedTravelRequirements(
            starting_location=inputs.starting_location,
            destinations=destinations,
            traveller_count=inputs.traveller_count,
            start_date=start_date,
            end_date=end_date,
            trip_duration_days=duration,
            trip_type=trip_type,
            ending_location=ending_location,
            accommodation=accommodation,
            avoid_preferences=avoid_preferences,
            special_instructions=inputs.special_instructions,
        ),
        applied_defaults=defaults,
        derived_values=derived,
        warnings=warnings,
    )
