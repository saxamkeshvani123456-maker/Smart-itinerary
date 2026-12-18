import re
from dataclasses import dataclass
from datetime import timedelta

from app.itinerary.generation_profile import MAX_ITINERARY_DAYS
from app.itinerary.metadata import canonical_image_hint
from app.itinerary.provenance import (
    AMER_FORT_NAMES,
    AMER_LOCALITIES,
    identity_matches,
    jaipur_fort_identity,
    label_key,
    labels_connected,
)
from app.itinerary.schedule import (
    check_schedule,
    clock_minutes,
    initial_utc_offset,
    resolve_activity_elapsed,
)
from app.itinerary.schemas import (
    Activity,
    Destination,
    ImageSearchHint,
    ItineraryDay,
    ItineraryResult,
    TripOverview,
)
from app.travel.schemas import NormalizedTravelRequirements

_ACTIVITY_PREFIX_RE = re.compile(
    r"^(?:(?:morning|afternoon|evening|sunset|sunrise|half[- ]day|full[- ]day|"
    r"guided|private|optional)\s+)*"
    r"(?:guided\s+tour(?:\s+of)?|tour(?:\s+of)?|visit(?:\s+to)?|explore|"
    r"walk(?:\s+(?:around|through|at))?|stroll(?:\s+(?:around|through|at))?|"
    r"sightseeing(?:\s+at)?|photo\s+stop\s+at|stop\s+at|see)\s+",
    re.IGNORECASE,
)
_PARENTHETICAL_RE = re.compile(r"\s*\([^)]*\)\s*$")


@dataclass(frozen=True, slots=True)
class RepairRecord:
    repair_type: str
    path: list[str | int]


@dataclass(frozen=True, slots=True)
class RepairSummary:
    plan: ItineraryResult
    records: tuple[RepairRecord, ...]


def repair_draft(
    plan: ItineraryResult, requirements: NormalizedTravelRequirements
) -> ItineraryResult:
    return repair_draft_with_telemetry(plan, requirements).plan


def repair_draft_with_telemetry(
    plan: ItineraryResult, requirements: NormalizedTravelRequirements
) -> RepairSummary:
    if plan.planning_status != "draft":
        return RepairSummary(plan, ())

    records: list[RepairRecord] = []
    days = _repair_activity_ids(plan.days, records)
    days = _repair_activity_durations(days, records)
    destinations = list(plan.destinations)
    days = _link_sightseeing(days, destinations, requirements.destinations, records)
    if not (requirements.special_instructions or requirements.avoid_preferences):
        days = _reconcile_schedule(days, records)
    days = _clear_transit_lodging(days, records)

    overview = plan.trip_overview
    if overview is not None:
        overview = _repair_overview_endpoints(overview, days, requirements, records)
        overview, days = _repair_dates(overview, days, requirements, records)
        overview = _repair_overnight_stays(overview, days, records)

    repaired = plan.model_copy(
        update={"trip_overview": overview, "days": days, "destinations": destinations}
    )
    return RepairSummary(repaired, tuple(records))


def _repair_activity_ids(
    days: list[ItineraryDay], records: list[RepairRecord]
) -> list[ItineraryDay]:
    updated_days: list[ItineraryDay] = []
    for day_index, day in enumerate(days):
        changed = False
        activities: list[Activity] = []
        for pos, activity in enumerate(day.activities, start=1):
            expected_id = f"d{day.day_number}-a{pos}"
            if activity.activity_id != expected_id:
                activities.append(activity.model_copy(update={"activity_id": expected_id}))
                records.append(
                    RepairRecord(
                        "activity_id",
                        ["days", day_index, "activities", pos - 1, "activity_id"],
                    )
                )
                changed = True
            else:
                activities.append(activity)
        updated_days.append(day.model_copy(update={"activities": activities}) if changed else day)
    return updated_days


def _repair_activity_durations(
    days: list[ItineraryDay], records: list[RepairRecord]
) -> list[ItineraryDay]:
    if not days:
        return days
    offset = initial_utc_offset(days)
    last_arrival_day = len(days) - 1
    updated_days: list[ItineraryDay] = []

    for day_index, day in enumerate(days):
        changed = False
        activities: list[Activity] = []
        for act_index, activity in enumerate(day.activities):
            elapsed, offset = resolve_activity_elapsed(
                activity, day_index, offset, last_arrival_day
            )
            if elapsed is not None and elapsed != activity.estimated_duration_minutes:
                activities.append(
                    activity.model_copy(update={"estimated_duration_minutes": elapsed})
                )
                records.append(
                    RepairRecord(
                        "activity_duration",
                        [
                            "days",
                            day_index,
                            "activities",
                            act_index,
                            "estimated_duration_minutes",
                        ],
                    )
                )
                changed = True
            else:
                activities.append(activity)
        updated_days.append(day.model_copy(update={"activities": activities}) if changed else day)
    return updated_days


def _attraction_aliases(item: Destination) -> set[str]:
    aliases: set[str] = set()
    if item.recognized_name:
        rec = label_key(item.recognized_name)
        if rec:
            aliases.add(rec[0])
            stripped = label_key(_PARENTHETICAL_RE.sub("", item.recognized_name))
            if stripped:
                aliases.add(stripped[0])
    if (
        item.source == "requested"
        and item.original_destination
        and identity_matches(item, item.original_destination)
    ):
        orig = label_key(item.original_destination)
        if orig:
            aliases.add(orig[0])
    if jaipur_fort_identity(item):
        aliases.update(AMER_FORT_NAMES)
    return aliases


def _activity_name_keys(name: str) -> set[str]:
    keys: set[str] = set()
    raw = name.strip()
    variants = [raw, _ACTIVITY_PREFIX_RE.sub("", raw)]
    expanded: list[str] = []
    for variant in variants:
        expanded.append(variant)
        expanded.append(_PARENTHETICAL_RE.sub("", variant))
    for candidate in expanded:
        parts = label_key(candidate)
        if parts:
            keys.add(parts[0])
    return keys


def _item_geography(item: Destination) -> set[str]:
    geo: set[str] = set()
    for field in (item.city, item.region, item.country):
        if field:
            geo.update(label_key(field))
    if item.recognized_name:
        geo.update(label_key(item.recognized_name)[1:])
    if jaipur_fort_identity(item):
        geo.update(AMER_LOCALITIES | {"rajasthan", "india"})
    return geo


def _compatible_parent(parent: Destination | None, item: Destination) -> bool:
    if parent is None:
        return True
    parent_key = label_key(parent.recognized_name or "")
    if not parent_key:
        return False
    # Country-level parents can contain attractions in any region of that country.
    if (
        parent.destination_type == "region"
        and parent.country
        and label_key(parent.country) == parent_key
    ):
        return label_key(item.country or "") == parent_key
    if item.destination_id in parent.associated_attraction_ids:
        return True
    parent_term = parent_key[0]
    if parent.destination_type == "city":
        item_city = label_key(item.city or "")
        if item_city:
            return item_city[0] == parent_term or (
                jaipur_fort_identity(item) and parent_term in AMER_LOCALITIES
            )
        return parent_term in _item_geography(item)
    item_region = label_key(item.region or "")
    if item_region:
        return item_region[0] == parent_term
    return parent_term in _item_geography(item)


def _matches_attraction(
    activity: Activity,
    parent: Destination | None,
    item: Destination,
    itinerary_places: set[str],
    aliases_by_id: dict[str, set[str]],
) -> bool:
    if not _compatible_parent(parent, item):
        return False
    aliases = aliases_by_id[item.destination_id]
    act_names = _activity_name_keys(activity.name)
    loc_parts = label_key(activity.location)
    loc_first = loc_parts[0] if loc_parts else ""
    name_hit = bool(act_names & aliases)
    loc_hit = bool(loc_first and loc_first in aliases)
    if not (name_hit or loc_hit):
        return False
    if (
        not loc_hit
        and loc_first
        and any(
            other_id != item.destination_id and loc_first in other_aliases
            for other_id, other_aliases in aliases_by_id.items()
        )
    ):
        return False
    if not loc_parts:
        return False
    loc_set = set(loc_parts)
    item_geo = _item_geography(item)
    conflicting_places = (loc_set & itinerary_places) - item_geo - aliases
    if conflicting_places:
        return False
    if loc_hit:
        return True
    city_parts = label_key(item.city or "")
    if city_parts:
        if city_parts[0] in loc_set:
            return True
        if jaipur_fort_identity(item) and bool(loc_set & AMER_LOCALITIES):
            return True
        return False
    return bool(loc_set & item_geo)


def _link_sightseeing(
    days: list[ItineraryDay],
    destinations: list[Destination],
    requested_labels: list[str],
    records: list[RepairRecord],
) -> list[ItineraryDay]:
    by_id = {item.destination_id: item for item in destinations}
    attractions = [
        item
        for item in destinations
        if item.destination_type == "attraction" and item.recognized_name and not item.uncertainty
    ]
    aliases_by_id = {item.destination_id: _attraction_aliases(item) for item in attractions}
    itinerary_places = {
        part
        for item in destinations
        for field in (item.city, item.region, item.country)
        if field
        for part in label_key(field)
    }

    updated_days: list[ItineraryDay] = []
    for day_index, day in enumerate(days):
        changed = False
        activities: list[Activity] = []
        for act_index, activity in enumerate(day.activities):
            if activity.activity_type != "sightseeing":
                activities.append(activity)
                continue
            parent = by_id.get(activity.destination_id or "")
            if activity.destination_id is not None and (
                parent is None
                or parent.destination_type not in {"city", "region"}
                or not parent.recognized_name
                or parent.uncertainty
            ):
                activities.append(activity)
                continue
            candidates = [
                item
                for item in attractions
                if _matches_attraction(activity, parent, item, itinerary_places, aliases_by_id)
            ]
            if len(candidates) == 1:
                activities.append(
                    activity.model_copy(update={"destination_id": candidates[0].destination_id})
                )
                records.append(
                    RepairRecord(
                        "sightseeing_reference",
                        ["days", day_index, "activities", act_index, "destination_id"],
                    )
                )
                changed = True
            elif not candidates:
                new_place = _catalog_visit(activity, parent, destinations, requested_labels)
                if new_place is None:
                    activities.append(activity)
                    continue
                for catalog_index, item in enumerate(destinations):
                    if item.destination_type not in {"city", "region"}:
                        continue
                    if item is parent or (
                        item.destination_type == "city"
                        and label_key(item.city or "") == label_key(new_place.city or "")
                        and label_key(item.country or "") == label_key(new_place.country or "")
                    ):
                        updated_parent = item.model_copy(
                            update={
                                "associated_attraction_ids": [
                                    *item.associated_attraction_ids,
                                    new_place.destination_id,
                                ]
                            }
                        )
                        destinations[catalog_index] = updated_parent
                        by_id[item.destination_id] = updated_parent
                destinations.append(new_place)
                by_id[new_place.destination_id] = new_place
                attractions.append(new_place)
                aliases_by_id[new_place.destination_id] = _attraction_aliases(new_place)
                activities.append(
                    activity.model_copy(
                        update={"destination_id": new_place.destination_id, "mandatory": False}
                    )
                )
                records.append(
                    RepairRecord(
                        "catalog_discovered_visit",
                        ["days", day_index, "activities", act_index, "destination_id"],
                    )
                )
                changed = True
            else:
                activities.append(activity)
        updated_days.append(day.model_copy(update={"activities": activities}) if changed else day)
    return updated_days


def _catalog_visit(
    activity: Activity,
    parent: Destination | None,
    destinations: list[Destination],
    requested_labels: list[str],
) -> Destination | None:
    # Use the model's explicit visit name and existing geographic data, never guess a place.
    raw_name = _ACTIVITY_PREFIX_RE.sub("", activity.name).strip()
    location = label_key(activity.location)
    names = _activity_name_keys(raw_name)
    if not names or not location or not raw_name:
        return None
    if any(names & _activity_name_keys(label) for label in requested_labels) or any(
        names & _attraction_aliases(item) for item in destinations if item.source == "requested"
    ):
        return None
    if any(
        names & _attraction_aliases(item)
        for item in destinations
        if item.destination_type == "attraction"
    ):
        return None
    # A location must identify either the same named visit or a known city. A generic city
    # tour may be leisure, but is not sufficient evidence to construct a new attraction.
    cities = [
        item
        for item in destinations
        if item.destination_type == "city"
        and item.city
        and item.country
        and not item.uncertainty
        and (city_parts := label_key(item.city))
        and city_parts[0] in location
    ]
    if parent is not None and parent.destination_type == "city" and parent not in cities:
        return None
    if len(cities) != 1:
        return None
    city = cities[0]
    city_key = label_key(city.city or "")[0]
    if city_key in names or names & {
        key[0]
        for item in destinations
        if item.destination_type in {"city", "region"}
        and (key := label_key(item.recognized_name or ""))
    }:
        return None
    if location[0] in names and len(location) >= 2:
        geographic_parts = location[1:]
    elif location[0] == city_key and _ACTIVITY_PREFIX_RE.match(activity.name):
        geographic_parts = location
        if re.fullmatch(
            r"(?:the |a |an )?(?:local |nearby |city )?"
            r"(?:market|museum|park|area|neighborhood|neighbourhood|shops|sights|"
            r"attractions|city|town|downtown|free time|shopping|sightseeing)",
            raw_name,
            re.I,
        ):
            return None
    else:
        return None
    if parent is not None and not _compatible_parent(parent, city):
        return None
    # A structured location naming the same attraction and its city supplies the evidence.
    known_geo = _item_geography(city)
    if not set(geographic_parts) <= known_geo:
        return None
    identifier = f"visit-{activity.activity_id}"
    if any(item.destination_id == identifier for item in destinations):
        return None
    place = Destination(
        destination_id=identifier,
        original_destination=None,
        recognized_name=raw_name.split(",")[0],
        destination_type="attraction",
        city=city.city,
        region=city.region,
        country=city.country,
        source="discovered",
        mandatory=False,
        associated_attraction_ids=[],
        uncertainty=None,
        image_search=None,
    )
    hint = canonical_image_hint(place)
    return place.model_copy(
        update={"image_search": ImageSearchHint.model_validate(hint) if hint else None}
    )


def _reconcile_schedule(
    days: list[ItineraryDay], records: list[RepairRecord]
) -> list[ItineraryDay]:
    """Fit estimated activities into the day while preserving fixed legs and visit durations."""
    schedule = check_schedule(days)
    if not schedule.conflicts:
        return days
    updated = list(days)
    changes: list[RepairRecord] = []
    conflict_days = {issue.path[1] for issue in schedule.issues if issue.code == "activity_overlap"}
    for day_index, day in enumerate(days):
        if day_index not in conflict_days or not day.activities:
            continue
        arrival = schedule.overnight_arrivals.get(day_index)
        arrival_conflict = (
            arrival is not None and clock_minutes(day.activities[0].estimated_start_time) < arrival
        )
        cursor = (arrival + 30 if arrival is not None and arrival_conflict else arrival) or 0
        activities: list[Activity] = []
        day_changes: list[RepairRecord] = []
        for index, activity in enumerate(day.activities):
            start = clock_minutes(activity.estimated_start_time)
            end = clock_minutes(activity.estimated_end_time)
            if start < cursor:
                text = " ".join([activity.name, activity.description, *activity.assumptions])
                if (
                    activity.timing is not None
                    or end <= start
                    or re.search(
                        r"\b(?:fixed|reserved|confirmed|booking|appointment)\b|"
                        r"\d{1,2}:\d{2}",
                        text,
                        re.I,
                    )
                    or (
                        activity.activity_type == "transportation"
                        and (
                            not re.search(
                                r"\b(?:local|transfer|taxi|shuttle|metro|walk)\b",
                                activity.name,
                                re.I,
                            )
                            or re.search(r"\b(?:flight|train departure)\b", activity.name, re.I)
                        )
                    )
                ):
                    break
                # Preserve duration and later start times wherever possible.
                start = cursor
                end = start + activity.estimated_duration_minutes
                if end >= 1440:
                    break
                activity = activity.model_copy(
                    update={
                        "estimated_start_time": f"{start // 60:02}:{start % 60:02}",
                        "estimated_end_time": f"{end // 60:02}:{end % 60:02}",
                    }
                )
                day_changes.append(
                    RepairRecord("schedule_overlap", ["days", day_index, "activities", index])
                )
            activities.append(activity)
            cursor = end
        else:
            if day_changes:
                updated[day_index] = day.model_copy(
                    update={
                        "activities": activities,
                        "warnings": [
                            *day.warnings,
                            "Estimated activities were adjusted to avoid overlapping time slots. "
                            "Confirm transfer buffers and attraction opening times.",
                        ],
                    }
                )
                changes.extend(day_changes)
    # Reject any adjustment that creates another timing conflict or leaves an affected day invalid.
    if not changes or check_schedule(updated).issues:
        return days
    records.extend(changes)
    return updated


def _clear_transit_lodging(
    days: list[ItineraryDay], records: list[RepairRecord]
) -> list[ItineraryDay]:
    """An objectively timed transit night cannot be counted as a hotel stay."""
    schedule = check_schedule(days)
    if schedule.issues:
        return days
    updated = list(days)
    for index in schedule.transit_nights:
        day = days[index]
        if not (day.overnight_location or day.accommodation):
            continue
        if any(
            activity.activity_type == "check_in"
            and not re.search(r"\b(?:airport|airline|flight)\b", activity.name, re.I)
            for activity in day.activities
        ):
            continue
        updated[index] = day.model_copy(update={"overnight_location": None, "accommodation": None})
        records.append(RepairRecord("lodging_during_transit", ["days", index]))
    return updated


def _repair_overview_endpoints(
    overview: TripOverview,
    days: list[ItineraryDay],
    requirements: NormalizedTravelRequirements,
    records: list[RepairRecord],
) -> TripOverview:
    if not days:
        return overview
    updates: dict[str, object] = {}
    anchors = (
        ("starting_location", requirements.starting_location, days[0].starting_location),
        ("ending_location", requirements.ending_location, days[-1].ending_location),
    )
    for field, requested, scheduled in anchors:
        if requested is None:
            continue
        stated = getattr(overview, field)
        s_parts, r_parts = label_key(stated), label_key(requested)
        if not s_parts or not r_parts or s_parts == r_parts:
            continue
        if (
            (
                " ".join(s_parts) == " ".join(r_parts)
                or (
                    s_parts[0] == r_parts[0]
                    and (set(s_parts) <= set(r_parts) or set(r_parts) <= set(s_parts))
                )
            )
            and labels_connected(stated, requested)
            and labels_connected(scheduled, requested)
        ):
            updates[field] = requested
            records.append(RepairRecord("route_anchor", ["trip_overview", field]))
    return overview.model_copy(update=updates) if updates else overview


def _repair_dates(
    overview: TripOverview,
    days: list[ItineraryDay],
    requirements: NormalizedTravelRequirements,
    records: list[RepairRecord],
) -> tuple[TripOverview, list[ItineraryDay]]:
    start, end = requirements.start_date, requirements.end_date
    if start is None and end is None:
        return overview, days
    duration = overview.duration_days
    if (
        duration > MAX_ITINERARY_DAYS
        or duration != len(days)
        or (
            requirements.trip_duration_days is not None
            and duration != requirements.trip_duration_days
        )
    ):
        return overview, days
    try:
        if start is not None:
            first = start
        else:
            assert end is not None
            first = end - timedelta(days=duration - 1)
        last = first + timedelta(days=duration - 1)
    except OverflowError:
        return overview, days

    if end is not None and last != end:
        return overview, days
    if (overview.start_date is not None and overview.start_date != first) or (
        overview.end_date is not None and overview.end_date != last
    ):
        return overview, days
    if any(
        day.date is not None and day.date != first + timedelta(days=idx)
        for idx, day in enumerate(days)
    ):
        return overview, days

    overview_updates: dict[str, object] = {}
    if overview.start_date is None:
        overview_updates["start_date"] = first
        records.append(RepairRecord("overview_start_date", ["trip_overview", "start_date"]))
    if overview.end_date is None:
        overview_updates["end_date"] = last
        records.append(RepairRecord("overview_end_date", ["trip_overview", "end_date"]))
    updated_overview = (
        overview.model_copy(update=overview_updates) if overview_updates else overview
    )

    updated_days: list[ItineraryDay] = []
    for idx, day in enumerate(days):
        expected = first + timedelta(days=idx)
        if day.date is None:
            updated_days.append(day.model_copy(update={"date": expected}))
            records.append(RepairRecord("daily_date", ["days", idx, "date"]))
        else:
            updated_days.append(day)
    return updated_overview, updated_days


def _repair_overnight_stays(
    overview: TripOverview,
    days: list[ItineraryDay],
    records: list[RepairRecord],
) -> TripOverview:
    if not days:
        return overview
    transit_nights = check_schedule(days).transit_nights
    if days[-1].overnight_location:
        return overview
    if any(
        idx < len(days) - 1 and idx not in transit_nights and not day.overnight_location
        for idx, day in enumerate(days)
    ):
        return overview
    if any(
        idx in transit_nights and (day.overnight_location or day.accommodation)
        for idx, day in enumerate(days)
    ):
        return overview
    expected_stays = sum(1 for day in days if bool(day.overnight_location))
    if overview.overnight_stays == expected_stays:
        return overview
    records.append(RepairRecord("overnight_count", ["trip_overview", "overnight_stays"]))
    return overview.model_copy(update={"overnight_stays": expected_stays})
