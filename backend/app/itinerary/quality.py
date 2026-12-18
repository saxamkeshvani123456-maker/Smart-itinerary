import re

from app.itinerary.provenance import label_key, labels_connected
from app.itinerary.report import ItineraryQuality, QualityWarning
from app.itinerary.schedule import check_schedule, clock_minutes
from app.itinerary.schemas import Activity, Destination, ItineraryResult
from app.itinerary.validation import DRIVING
from app.travel.schemas import NormalizedTravelRequirements

MEAL_WINDOWS = ((480, 600), (720, 840), (1080, 1200))
LONG_DRIVE_MINUTES = 240
FULL_DAY_TARGET_END = 20 * 60 + 30
EVENING_START = 18 * 60
SUBSTANTIAL_TRAVEL_MINUTES = 180
GENERIC_EVENING_ACTIVITY = re.compile(
    r"(?:farewell )?evening (?:leisure|walk|promenade)",
    re.IGNORECASE,
)
LOCAL_TRANSPORT = re.compile(
    r"\b(?:local|transfer|taxi|metro|shuttle|walk(?:ing)?|rickshaw|tram)\b", re.IGNORECASE
)
REST_DAY_REQUEST = re.compile(
    r"\b(?:include|schedule|plan|add|need|want|allow|dedicate)\b"
    r"[^.!?;]{0,40}\b(?:rest days?|days? of rest)\b",
    re.IGNORECASE,
)
REST_RATIONALE = re.compile(
    r"\b(?:recover\w*|jet lag|acclimati\w*|medical|mobility|health|fatigue)\b",
    re.IGNORECASE,
)


EARLY_FINISH_REASON = re.compile(
    r"\b(?:early (?:afternoon |evening )?(?:departure|finish|return)|"
    r"(?:quiet|free) (?:afternoon|evening)|(?:no|avoid|skip) (?:late|evening|night) "
    r"(?:activities|outings|travel|walking|sightseeing)|"
    r"(?:return|back|finish|ending) by|curfew|unsafe|safety restriction|"
    r"accessibility|medical|mobility|fatigue|jet lag|recovery|seasonal closure|limited hours)\b",
    re.IGNORECASE,
)


def _optional_attraction(item: Destination, requested_names: set[str]) -> bool:
    name = label_key(item.recognized_name or "")
    return (
        item.destination_type == "attraction"
        and item.source == "discovered"
        and item.request_ref is None
        and item.original_destination is None
        and not item.mandatory
        and bool(name)
        and name[0] not in requested_names
    )


def normalize_optional_sightseeing(
    plan: ItineraryResult,
    requirements: NormalizedTravelRequirements,
) -> tuple[ItineraryResult, int]:
    requested_names = {key[0] for label in requirements.destinations if (key := label_key(label))}
    requested_names.update(
        key[0]
        for item in plan.destinations
        if item.source == "requested" and (key := label_key(item.recognized_name or ""))
    )
    optional_ids = {
        item.destination_id
        for item in plan.destinations
        if _optional_attraction(item, requested_names)
    }
    count = 0
    days = []
    for day in plan.days:
        activities = []
        for activity in day.activities:
            if (
                activity.activity_type == "sightseeing"
                and activity.mandatory
                and activity.destination_id in optional_ids
            ):
                activity = activity.model_copy(update={"mandatory": False})
                count += 1
            activities.append(activity)
        days.append(day.model_copy(update={"activities": activities}))
    return plan.model_copy(update={"days": days}), count


def _intervals(activities: list[Activity]) -> list[tuple[Activity, int, int]]:
    intervals = []
    for activity in activities:
        start = clock_minutes(activity.estimated_start_time)
        end = clock_minutes(activity.estimated_end_time)
        if activity.timing is not None and (
            activity.timing.end_day_offset != 0
            or activity.timing.start_utc_offset_minutes != activity.timing.end_utc_offset_minutes
        ):
            continue
        if end > start:
            intervals.append((activity, start, end))
    return intervals


def _meal_break_available(
    intervals: list[tuple[Activity, int, int]],
    start: int,
    end: int,
) -> bool:
    # Clip gaps to the part of the meal window spanned by the itinerary.
    cursor = max(start, intervals[0][1])
    end = min(end, max(stop for _, _, stop in intervals))
    for _, begin, stop in intervals:
        if min(begin, end) - cursor >= 30:
            return True
        cursor = max(cursor, stop)
    return end - cursor >= 30


def review_quality(
    plan: ItineraryResult,
    requirements: NormalizedTravelRequirements,
    normalized_optional: int,
) -> ItineraryQuality:
    places = {place.destination_id: place for place in plan.destinations}
    warnings: list[QualityWarning] = []
    visited: set[str] = set()
    discoveries: set[str] = set()
    meals = breaks = local_days = 0
    longest: int | None = None
    rests = requirements.special_instructions or ""
    rest_requested = bool(REST_DAY_REQUEST.search(rests)) and not re.search(
        r"\b(?:no|not|avoid|skip)\b[^.!?;]{0,40}\brest days?\b", rests, re.IGNORECASE
    )
    lodging = [label_key(day.overnight_location) for day in plan.days if day.overnight_location]
    overnight_arrivals = check_schedule(plan.days).overnight_arrivals
    restricted_evenings = bool(
        EARLY_FINISH_REASON.search(" ".join([rests, *requirements.avoid_preferences]))
    )
    for day in plan.days:

        def warn(code: str, message: str, day_number: int = day.day_number) -> None:
            warnings.append(QualityWarning(code=code, day_number=day_number, message=message))

        kinds = {activity.activity_type for activity in day.activities}
        meals += sum(activity.activity_type == "meal" for activity in day.activities)
        breaks += sum(activity.activity_type == "rest" for activity in day.activities)
        intervals = sorted(_intervals(day.activities), key=lambda entry: entry[1])
        has_local_leg = any(
            item.activity_type == "transportation"
            and LOCAL_TRANSPORT.search(f"{item.name} {item.description}")
            for item in day.activities
        )
        local_days += int(has_local_leg)
        sightseeing_locations: set[tuple[str, ...]] = set()
        for activity in day.activities:
            if activity.activity_type == "transportation" and DRIVING.search(
                f"{activity.name} {activity.description}"
            ):
                minutes = activity.estimated_duration_minutes
                longest = max(longest or 0, minutes)
                if minutes > LONG_DRIVE_MINUTES:
                    warn(
                        "long_drive",
                        "A drive exceeds four estimated hours. Review breaks or alternatives.",
                    )
            if activity.activity_type != "sightseeing":
                continue
            place = places.get(activity.destination_id or "")
            if place is not None:
                visited.add(place.destination_id)
                if place.source == "discovered":
                    discoveries.add(place.destination_id)
                    if place.city and not any(
                        set(label_key(place.city)) <= set(label_key(location))
                        for location in (
                            day.starting_location,
                            day.ending_location,
                            activity.location,
                        )
                    ):
                        warn(
                            "discovery_location_unclear",
                            "Review how this discovery fits the day's route.",
                        )
                    if activity.mandatory:
                        warn(
                            "discovered_marked_mandatory",
                            "Review the mandatory flag on a discovered visit.",
                        )
            if key := label_key(activity.location):
                sightseeing_locations.add(key)
        if (
            not has_local_leg
            and sightseeing_locations
            and (len(sightseeing_locations) > 1 or "transportation" in kinds)
        ):
            warn(
                "local_transfer_implicit",
                "Check whether walking or local transfers need explicit time.",
            )
        if (
            "rest" in kinds
            and kinds <= {"meal", "rest", "check_in", "checkout"}
            and not (
                rest_requested
                or REST_RATIONALE.search(
                    " ".join(
                        [
                            day.title,
                            *day.warnings,
                            *(item.description for item in day.activities),
                        ]
                    )
                )
            )
        ):
            warn(
                "rest_day_without_reason",
                "A rest-only day has no stated request or recovery reason.",
            )
        if intervals:
            first = min(start for _, start, _ in intervals)
            last = max(end for _, _, end in intervals)
            if any(
                first <= start + 30
                and last >= end - 30
                and not any(
                    item.activity_type == "meal" and meal_start < end and meal_end > start
                    for item, meal_start, meal_end in intervals
                )
                and not (
                    len(intervals) == len(day.activities)
                    and _meal_break_available(intervals, start, end)
                )
                for start, end in MEAL_WINDOWS
            ):
                warn(
                    "meal_opportunity_missing",
                    "A meal window is covered without a scheduled meal or a visible meal break.",
                )
            travel_minutes = sum(
                activity.estimated_duration_minutes
                for activity in day.activities
                if activity.activity_type == "transportation"
                and not LOCAL_TRANSPORT.search(f"{activity.name} {activity.description}")
            )
            full_local_day = (
                day.day_type in {"sightseeing", "mixed"}
                and bool(kinds.intersection({"sightseeing", "leisure"}))
                and day.day_number - 1 not in overnight_arrivals
                and travel_minutes < SUBSTANTIAL_TRAVEL_MINUTES
                and not restricted_evenings
                and not EARLY_FINISH_REASON.search(" ".join([day.title, *day.warnings]))
                and len(intervals) == len(day.activities)
            )
            if full_local_day:
                if last < FULL_DAY_TARGET_END:
                    warn(
                        "short_sightseeing_day",
                        "This local day ends before 20:30. A full sightseeing day should "
                        "normally include an evening experience and dinner.",
                    )
                elif not any(
                    item.activity_type in {"sightseeing", "leisure"}
                    and (
                        not GENERIC_EVENING_ACTIVITY.fullmatch(item.name.strip())
                        or (
                            bool(label_key(item.location))
                            and not any(
                                labels_connected(item.location, location)
                                for location in (day.starting_location, day.ending_location)
                            )
                        )
                    )
                    and not re.match(r"\s*(?:free time|rest|relaxation|hotel)\b", item.name, re.I)
                    and end >= EVENING_START + 30
                    and end - max(start, EVENING_START) >= 30
                    for item, start, end in intervals
                ):
                    warn(
                        "evening_activity_missing",
                        "The evening contains no substantive sightseeing or leisure activity.",
                    )
            if (
                day.day_type in {"sightseeing", "mixed"}
                and not requirements.special_instructions
                and not requirements.avoid_preferences
                and not day.warnings
                and kinds <= {"meal", "rest", "check_in", "checkout"}
            ):
                warn(
                    "sightseeing_missing", "A sightseeing day contains only supporting activities."
                )
            active = sum(
                end - start
                for item, start, end in intervals
                if item.activity_type not in {"meal", "rest"}
            )
            if (
                active >= 360
                and not kinds.intersection({"meal", "rest"})
                and not any(
                    next_start - end >= 30
                    for (_, _, end), (_, next_start, _) in zip(
                        intervals, intervals[1:], strict=False
                    )
                )
            ):
                warn("rest_opportunity_missing", "A long active day lacks a visible break.")
    return ItineraryQuality(
        duration_days=len(plan.days),
        distinct_sightseeing_attractions=len(visited),
        scheduled_discoveries=len(discoveries),
        meal_opportunities=meals,
        rest_opportunities=breaks,
        local_transport_days=local_days,
        overnight_location_changes=sum(a != b for a, b in zip(lodging, lodging[1:], strict=False)),
        longest_identified_drive_minutes=longest,
        normalized_optional_sightseeing=normalized_optional,
        warnings=warnings,
    )
