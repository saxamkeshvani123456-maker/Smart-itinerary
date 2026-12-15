from datetime import timedelta

from app.travel.schemas import DerivedValues, TravelRequirementsInput, TripType


class InvalidTravelRequirement(ValueError):
    def __init__(self, field: str, code: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.code = code


def derive_dates(requirements: TravelRequirementsInput) -> DerivedValues:
    start, end = requirements.start_date, requirements.end_date
    duration = requirements.trip_duration_days

    if start is not None and end is not None:
        if end < start:
            raise InvalidTravelRequirement(
                "end_date", "date_order", "End date must be on or after the start date."
            )
        inclusive_days = (end - start).days + 1
        if duration is None:
            return DerivedValues(trip_duration_days=inclusive_days)
        if duration != inclusive_days:
            raise InvalidTravelRequirement(
                "trip_duration_days",
                "duration_conflict",
                "Duration must match the inclusive number of days between the dates.",
            )
    elif duration is not None:
        try:
            if start is not None:
                return DerivedValues(end_date=start + timedelta(days=duration - 1))
            if end is not None:
                return DerivedValues(start_date=end - timedelta(days=duration - 1))
        except OverflowError:
            raise InvalidTravelRequirement(
                "trip_duration_days",
                "date_out_of_range",
                "The duration and supplied date would produce a date outside years 0001–9999.",
            ) from None
    return DerivedValues()


def validate_round_trip(start: str, end: str, trip_type: TripType) -> None:
    if trip_type != "round_trip":
        return

    # A shorter label may omit a qualifier shared by the longer label.
    start_parts = [part.split() for part in start.casefold().split(",")]
    end_parts = [part.split() for part in end.casefold().split(",")]
    shared_length = min(len(start_parts), len(end_parts))
    if start_parts[:shared_length] != end_parts[:shared_length]:
        raise InvalidTravelRequirement(
            "ending_location",
            "round_trip_location_conflict",
            "Use matching location names and qualifiers for the start and end of a round trip.",
        )
