import re
from dataclasses import dataclass
from datetime import timedelta

from app.itinerary.generation_profile import MAX_ITINERARY_DAYS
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
from app.itinerary.schemas import Activity, Destination, ItineraryDay, ItineraryResult, TripOverview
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
    days = _link_sightseeing(days, plan.destinations, records)
    if not (requirements.special_instructions or requirements.avoid_preferences):
        days = _shift_rest(days, records)

    overview = plan.trip_overview
    if overview is not None:
        overview = _repair_overview_endpoints(overview, days, requirements, records)
        overview, days = _repair_dates(overview, days, requirements, records)
        overview = _repair_overnight_stays(overview, days, records)

    repaired = plan.model_copy(update={"trip_overview": overview, "days": days})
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
    if item.destination_id in parent.associated_attraction_ids:
        return True
    parent_key = label_key(parent.recognized_name or "")
    if not parent_key:
        return False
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
    records: list[RepairRecord],
) -> list[ItineraryDay]:
    by_id = {item.destination_id: item for item in destinations}
    attractions = [
        item
        for item in destinations
        if item.destination_type == "attraction" and item.recognized_name and not item.uncertainty
    ]
    if not attractions:
        return days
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
            else:
                activities.append(activity)
        updated_days.append(day.model_copy(update={"activities": activities}) if changed else day)
    return updated_days


def _shift_rest(days: list[ItineraryDay], records: list[RepairRecord]) -> list[ItineraryDay]:
    issues = check_schedule(days).issues
    if len(issues) != 1 or issues[0].code != "activity_overlap":
        return days
    day_index, index = issues[0].path[1], issues[0].path[3]
    assert isinstance(day_index, int) and isinstance(index, int)
    day = days[day_index]
    if not 0 < index < len(day.activities) - 1:
        return days
    before, rest, after = day.activities[index - 1 : index + 2]
    if (
        rest.activity_type != "rest"
        or rest.mandatory
        or rest.destination_id is not None
        or rest.name.strip().casefold() not in {"rest", "rest break", "break"}
        or rest.assumptions
        or re.search(r"\b(?:fixed|reserved|booking|appointment)\b|\d:\d", rest.description, re.I)
        or not label_key(rest.location)
        or any(a.timing is not None for a in day.activities)
        or any(
            a.activity_type in {"transportation", "check_in", "checkout"} for a in (before, after)
        )
        or label_key(before.location) != label_key(rest.location)
        or label_key(after.location) != label_key(rest.location)
    ):
        return days
    start = clock_minutes(before.estimated_end_time)
    end = start + rest.estimated_duration_minutes
    if not 0 < start - clock_minutes(rest.estimated_start_time) <= 5:
        return days
    if end > clock_minutes(after.estimated_start_time):
        return days
    activities = list(day.activities)
    activities[index] = rest.model_copy(
        update={
            "estimated_start_time": f"{start // 60:02}:{start % 60:02}",
            "estimated_end_time": f"{end // 60:02}:{end % 60:02}",
        }
    )
    updated_days = list(days)
    updated_days[day_index] = day.model_copy(update={"activities": activities})
    if check_schedule(updated_days).issues:
        return days
    records.append(RepairRecord("activity_overlap_rest", ["days", day_index, "activities", index]))
    return updated_days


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
            s_parts[0] == r_parts[0]
            and (set(s_parts) <= set(r_parts) or set(r_parts) <= set(s_parts))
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
