from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from app.itinerary.schemas import (
    AccommodationPlan,
    Activity,
    ActivityTiming,
    Destination,
    ImageSearchHint,
    ItineraryDay,
    ItineraryResult,
    PlanningStatus,
    TripOverview,
)
from app.travel.schemas import TravelRequirementsInput
from app.travel.service import normalize_requirements


@dataclass(frozen=True, slots=True)
class Place:
    name: str
    city: str
    kind: Literal["city", "attraction"]


@dataclass(frozen=True, slots=True)
class EvaluationCase:
    name: str
    inputs: TravelRequirementsInput
    places: tuple[Place, ...]
    expected: PlanningStatus | Literal["itinerary_duration_unsupported"]
    live: bool


JAIPUR = Place("Jaipur", "Jaipur", "city")
JODHPUR = Place("Jodhpur", "Jodhpur", "city")
LAKE = Place("Lake Pichola", "Udaipur", "attraction")
FORT = Place("Amber Fort", "Jaipur", "attraction")
PALACE = Place("City Palace, Jaipur", "Jaipur", "attraction")


def _case(
    name: str,
    places: tuple[Place, ...],
    *,
    expected: PlanningStatus | Literal["itinerary_duration_unsupported"] = "draft",
    live: bool = False,
    **fields: object,
) -> EvaluationCase:
    return EvaluationCase(
        name,
        TravelRequirementsInput.model_validate(
            {
                "starting_location": "Ahmedabad",
                "destinations": [place.name for place in places],
                "traveller_count": 2,
            }
            | fields
        ),
        places,
        expected,
        live,
    )


CASES = (
    _case("single-city", (JAIPUR,), live=True),
    _case("mandatory-attraction", (FORT,)),
    _case("same-city-attractions", (FORT, PALACE)),
    _case("multiple-cities", (JAIPUR, JODHPUR)),
    _case("mixed-destinations", (JAIPUR, LAKE, JODHPUR), live=True, traveller_count=4),
    _case(
        "mixed-quality-baseline",
        (JAIPUR, LAKE, JODHPUR),
        live=True,
        traveller_count=4,
        avoid_preferences=["Night travel"],
        special_instructions=("Include famous historical attractions and sufficient rest periods."),
    ),
    _case("automatic-duration", (JAIPUR, LAKE)),
    _case(
        "fixed-dates",
        (FORT, PALACE),
        live=True,
        start_date="2027-04-10",
        end_date="2027-04-12",
        trip_duration_days=3,
    ),
    _case("one-way", (JAIPUR, JODHPUR), trip_type="one_way", ending_location="Jodhpur"),
    _case("accommodation", (JAIPUR, JODHPUR), accommodation="hostel"),
    _case(
        "preferences",
        (JAIPUR, FORT),
        avoid_preferences=["night travel"],
        special_instructions="Prefer vegetarian meals and allow longer breaks.",
    ),
    _case(
        "insufficient-duration", (FORT, LAKE, JODHPUR), trip_duration_days=1, expected="infeasible"
    ),
    _case("ambiguous", (Place("Springfield", "", "city"),), expected="clarification_required"),
    _case("overnight", (JAIPUR,), trip_type="one_way", trip_duration_days=2),
    _case(
        "unsupported-duration",
        (JAIPUR,),
        trip_duration_days=15,
        expected="itinerary_duration_unsupported",
    ),
)


def fixture_itinerary(case: EvaluationCase) -> ItineraryResult:
    """Build a synthetic planning fixture. Its timing is not travel evidence."""
    if case.name == "mixed-quality-baseline":
        return _quality_baseline(case)
    inputs = normalize_requirements(case.inputs).normalized_requirements
    if case.expected in {"infeasible", "clarification_required"}:
        return ItineraryResult(
            planning_status=case.expected,
            trip_title="Planning feedback",
            trip_summary="Synthetic evaluation fixture.",
            planning_assumptions=[],
            warnings=[],
            destinations=[],
            trip_overview=None,
            days=[],
            clarification_questions=["Which Springfield is intended?"]
            if case.expected == "clarification_required"
            else [],
            infeasibility_reasons=["The mandatory stops do not fit in the fixed duration."]
            if case.expected == "infeasible"
            else [],
        )
    length = inputs.trip_duration_days or max(2, len(case.places))
    start = inputs.starting_location
    ending = inputs.ending_location or case.places[-1].city
    overnight = case.name == "overnight"
    destinations = [_destination(place, position) for position, place in enumerate(case.places, 1)]
    days: list[ItineraryDay] = []
    location = start
    for index in range(length):
        visit_index = index - int(overnight)
        place = case.places[min(max(0, visit_index), len(case.places) - 1)]
        city = place.city
        day_end = ending if index == length - 1 else city
        stay = city if index < length - 1 and not overnight else None
        activities: list[Activity] = []
        if overnight and index == 0:
            leg = _activity(
                "transportation",
                f"Overnight train to {city}",
                f"{start} to {city}",
                "22:00",
                "06:00",
                480,
            )
            leg.timing = ActivityTiming(
                end_day_offset=1,
                start_utc_offset_minutes=330,
                end_utc_offset_minutes=330,
            )
            activities.append(leg)
        else:
            if city != location:
                activities.append(
                    _activity(
                        "transportation",
                        f"Travel to {city}",
                        f"{location} to {city}",
                        "08:00",
                        "10:00",
                        120,
                    )
                )
            if 0 <= visit_index < len(case.places):
                activities.append(
                    _activity(
                        "sightseeing" if place.kind == "attraction" else "leisure",
                        f"Visit {place.name}",
                        f"{place.name}, {city}",
                        "10:30",
                        "12:00",
                        90,
                        destination_id=destinations[visit_index].destination_id,
                    )
                )
            if not activities:
                activities.append(
                    _activity("rest", "Rest and meal time", city, "11:00", "12:00", 60)
                )
            if day_end != city:
                activities.append(
                    _activity(
                        "transportation",
                        f"Travel to {day_end}",
                        f"{city} to {day_end}",
                        "16:00",
                        "18:00",
                        120,
                    )
                )
        day_date = inputs.start_date + timedelta(days=index) if inputs.start_date else None
        days.append(
            ItineraryDay(
                day_number=index + 1,
                date=day_date,
                title=f"Day {index + 1}",
                day_type="travel" if overnight and index == 0 else "mixed",
                starting_location=location,
                ending_location=day_end,
                activities=activities,
                transportation_suggestions=["Use estimated transfer times."],
                overnight_location=stay,
                warnings=[],
                accommodation=AccommodationPlan(
                    preference=inputs.accommodation, area=city, requirements=[]
                )
                if stay
                else None,
            )
        )
        location = day_end

    return ItineraryResult(
        planning_status="draft",
        trip_title="Offline trip fixture",
        trip_summary="Synthetic schedule for deterministic checks.",
        planning_assumptions=["Travel estimates are synthetic."],
        warnings=[],
        clarification_questions=[],
        infeasibility_reasons=[],
        destinations=destinations,
        trip_overview=TripOverview(
            starting_location=start,
            ending_location=ending,
            trip_type=inputs.trip_type,
            traveller_count=inputs.traveller_count,
            duration_days=length,
            overnight_stays=sum(day.overnight_location is not None for day in days),
            start_date=inputs.start_date,
            end_date=inputs.end_date,
            transportation_modes=["train"],
            ordered_regions=list(dict.fromkeys(p.city for p in case.places)),
        ),
        days=days,
    )


def _destination(place: Place, position: int) -> Destination:
    return Destination(
        destination_id=f"dest-{position}",
        original_destination=place.name,
        recognized_name=place.name.split(",")[0],
        destination_type=place.kind,
        city=place.city,
        region="Rajasthan",
        country="India",
        source="requested",
        mandatory=True,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=ImageSearchHint(
            attraction_name=place.name.split(",")[0],
            city=place.city,
            region="Rajasthan",
            country="India",
            query=f"{place.name} {place.city} Rajasthan India",
        )
        if place.kind == "attraction"
        else None,
    )


def _quality_baseline(case: EvaluationCase) -> ItineraryResult:
    """Reconstruct the reported symptoms without claiming to reproduce the live response."""
    seed = EvaluationCase(
        "mixed-quality-seed",
        case.inputs.model_copy(update={"trip_duration_days": 9}),
        case.places,
        "draft",
        False,
    )
    plan = fixture_itinerary(seed)
    plan.days[0].activities = [
        _activity("transportation", "Drive to Jaipur", "Ahmedabad to Jaipur", "08:00", "18:00", 600)
    ]
    for index, (name, city, day_index) in enumerate(
        (
            ("Hawa Mahal", "Jaipur", 0),
            ("Mehrangarh Fort", "Jodhpur", 3),
            ("Jaswant Thada", "Jodhpur", 4),
        ),
        start=4,
    ):
        place = _destination(Place(name, city, "attraction"), index)
        place.source, place.mandatory, place.original_destination = "discovered", False, None
        plan.destinations.append(place)
        visit = _activity(
            "sightseeing",
            f"Visit {name}",
            f"{name}, {city}",
            "18:15" if day_index == 0 else "10:30",
            "19:15" if day_index == 0 else "11:30",
            60,
            destination_id=place.destination_id,
        )
        day = plan.days[day_index]
        if day_index == 0:
            day.activities.append(visit)
        else:
            day.activities = [visit]
    for day_index in (5, 6):
        plan.days[day_index].day_type = "rest"
    plan.days[7].activities = [
        _activity("leisure", "Explore the neighborhood", "Jodhpur", "10:00", "12:00", 120),
    ]
    return ItineraryResult.model_validate_json(plan.model_dump_json(), strict=True)


def _activity(
    kind: Literal["transportation", "sightseeing", "leisure", "rest"],
    name: str,
    location: str,
    start: str,
    end: str,
    duration: int,
    *,
    destination_id: str | None = None,
) -> Activity:
    return Activity(
        activity_id="",
        activity_type=kind,
        name=name,
        description="Synthetic fixture activity.",
        location=location,
        estimated_start_time=start,
        estimated_end_time=end,
        estimated_duration_minutes=duration,
        mandatory=destination_id is not None,
        destination_id=destination_id,
        assumptions=[],
    )
