import re
from dataclasses import dataclass
from datetime import timedelta

from app.itinerary.generation_profile import MAX_ITINERARY_DAYS
from app.itinerary.metadata import canonical_image_hint
from app.itinerary.provenance import (
    AMER_FORT_NAMES,
    AMER_LOCALITIES,
    fold_text,
    identity_matches,
    jaipur_fort_identity,
    label_key,
    labels_connected,
)
from app.itinerary.schedule import (
    DAY_MINUTES,
    activity_timing_error,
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
    r"(?:guided\s+tour(?:\s+of)?|boat\s+tour(?:\s+(?:of|on))?|scenic\s+flight(?:\s+over)?|"
    r"tour(?:\s+of)?|visit(?:\s+to)?|explore|"
    r"cruise(?:\s+(?:on|around|through|at))?|kayak(?:\s+(?:on|at))?|"
    r"hike(?:\s+(?:to|at|in))?|trek(?:\s+(?:to|at|in))?|stargazing(?:\s+at)?|"
    r"walk(?:\s+(?:around|through|at))?|stroll(?:\s+(?:around|through|at))?|"
    r"sightseeing(?:\s+at)?|photo\s+stop\s+at|stop\s+at|see)\s+",
    re.IGNORECASE,
)
_PARENTHETICAL_RE = re.compile(r"\s*\([^)]*\)\s*$")


_TIME_CONSTRAINT_RE = re.compile(
    r"\d{1,2}:\d{2}|\b\d{1,2}\s*(?:a\.?m\.?|p\.?m\.?)\b|\b(?:noon|midnight)\b",
    re.IGNORECASE,
)
_NIGHT_RESTRICTION_RE = re.compile(
    r"\b(?:no|avoid)\s+(?:any\s+)?(?:night(?:time)?|overnight)\s+(?:travel|driving)\b",
    re.IGNORECASE,
)
_DRIVING_TEXT_RE = re.compile(
    r"\b(?:drive|driving|by car|car transfer|road transfer|taxi)\b",
    re.IGNORECASE,
)
_FIXED_TIME_PHRASE_RE = re.compile(
    r"\b(?:fixed|reserved|confirmed|booked|ticketed|booking|appointment)\b|"
    r"\b(?:must\s+(?:start|depart|arrive|begin|end)|scheduled\s+(?:for|at))\s+\d{1,2}:\d{2}",
    re.IGNORECASE,
)
_LOCAL_TRANSFER_RE = re.compile(
    r"\b(?:local|transfer|taxi|shuttle|metro|walk|cab|uber|car|bus|coach|ferry|boat|"
    r"pick[- ]?up|drop[- ]?off|airport)\b",
    re.IGNORECASE,
)
_INTERCITY_LEG_RE = re.compile(
    r"\b(?:flight|train departure|rail departure)\b",
    re.IGNORECASE,
)
_ZERO_DURATION_PLACEHOLDER_RE = re.compile(
    r"\b(?:end\s+of\s+(?:the\s+)?(?:trip|journey|tour|itinerary|day)|"
    r"(?:trip|journey|tour)\s+(?:ends?|concludes?|completes?)|"
    r"final\s+arrival|arrival\s+(?:back\s+)?home|return\s+home|"
    r"arrive(?:s|d)?\s+(?:back\s+)?home|back\s+home|"
    r"back\s+at\s+(?:origin|start|home)|no\s+further\s+activities|"
    r"departure\s+complete)\b",
    re.IGNORECASE,
)
_ZERO_DURATION_ARRIVAL_RE = re.compile(
    r"^(?:final\s+)?arriv(?:e|es|ed|al)\b|\b(?:arrives?|arrival)\s+(?:in|at|back|home)\b",
    re.IGNORECASE,
)
_STRUCTURAL_SCHEDULE_CODES = frozenset(
    {"day_number", "invalid_timing", "activity_outside_trip", "activity_duration", "activity_order"}
)


def _has_explicit_time_constraint(special_instructions: str | None) -> bool:
    return bool(special_instructions and _TIME_CONSTRAINT_RE.search(special_instructions))


def _night_restrictions(requirements: NormalizedTravelRequirements) -> tuple[bool, bool]:
    text = ". ".join([*requirements.avoid_preferences, requirements.special_instructions or ""])
    no_night = bool(
        re.search(
            r"\b(?:no|avoid)\s+(?:any\s+)?(?:night(?:time)?|overnight)\s+travel\b", text, re.I
        )
    ) or any(
        option.casefold() in {"night travel", "overnight travel"}
        for option in requirements.avoid_preferences
    )
    no_night_driving = bool(_NIGHT_RESTRICTION_RE.search(text)) or any(
        option.casefold() in {"night driving", "overnight driving"}
        for option in requirements.avoid_preferences
    )
    return no_night, no_night_driving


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
    allow_clock_changes = not any(
        _has_explicit_time_constraint(text)
        for text in [requirements.special_instructions, *requirements.avoid_preferences]
    )
    days = _repair_activity_durations(days, records, allow_clock_changes)
    days, removed_placeholder = _remove_zero_duration_placeholders(days, records)
    if removed_placeholder:
        days = _repair_activity_ids(days, records)
    destinations = list(plan.destinations)
    days = _link_sightseeing(days, destinations, requirements.destinations, records)
    destinations = _repair_image_hints(destinations, records)
    if allow_clock_changes:
        days = _reconcile_schedule(days, records, _night_restrictions(requirements))
    days = _clear_transit_lodging(days, records)
    days = _restore_explicit_lodging_location(days, records)

    overview = plan.trip_overview
    if overview is not None:
        overview = _repair_overview_endpoints(overview, days, requirements, records)
        overview = _repair_ordered_regions(overview, requirements, records)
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


def _supported_arrival_clock(
    days: list[ItineraryDay], day_index: int, act_index: int
) -> str | None:
    """Choose a duration-derived clock only when the next activity corroborates it."""
    activities = days[day_index].activities
    leg = activities[act_index]
    timing = leg.timing
    if leg.activity_type != "transportation" or timing is None:
        return None
    context = " ".join([leg.name, leg.description, *leg.assumptions])
    if _FIXED_TIME_PHRASE_RE.search(context) or leg.estimated_end_time in context:
        return None

    day_offset, minute = divmod(
        clock_minutes(leg.estimated_start_time)
        + leg.estimated_duration_minutes
        + timing.end_utc_offset_minutes
        - timing.start_utc_offset_minutes,
        DAY_MINUTES,
    )
    if day_offset != timing.end_day_offset or not 0 <= day_index + day_offset < len(days):
        return None
    if day_offset == 0:
        following = activities[act_index + 1 :]
    elif day_offset > 0 and act_index == len(activities) - 1:
        if any(day.activities for day in days[day_index + 1 : day_index + day_offset]):
            return None
        following = days[day_index + day_offset].activities
    else:
        return None
    if not following:
        return None
    next_activity = following[0]
    if next_activity.timing and (
        next_activity.timing.start_utc_offset_minutes != timing.end_utc_offset_minutes
    ):
        return None
    next_start = clock_minutes(next_activity.estimated_start_time)
    if minute <= next_start < clock_minutes(leg.estimated_end_time):
        return f"{minute // 60:02}:{minute % 60:02}"
    return None


def _repair_activity_durations(
    days: list[ItineraryDay], records: list[RepairRecord], allow_clock_changes: bool
) -> list[ItineraryDay]:
    if not days:
        return days
    offset = initial_utc_offset(days)
    last_arrival_day = len(days) - 1
    updated_days: list[ItineraryDay] = []

    for day_index, day in enumerate(days):
        changed = False
        clamped = False
        activities: list[Activity] = []
        for act_index, activity in enumerate(day.activities):
            elapsed, offset = resolve_activity_elapsed(
                activity, day_index, offset, last_arrival_day
            )
            if (
                elapsed is None
                and allow_clock_changes
                and activity.timing is None
                and activity.activity_type in {"meal", "rest", "leisure", "sightseeing"}
            ):
                start = clock_minutes(activity.estimated_start_time)
                end = clock_minutes(activity.estimated_end_time)
                text = " ".join([activity.name, activity.description, *activity.assumptions])
                if (
                    end <= start
                    and start >= 1080
                    and end <= 180
                    and DAY_MINUTES + end - start == activity.estimated_duration_minutes
                    and 1439 - start >= 15
                    and not _FIXED_TIME_PHRASE_RE.search(text)
                ):
                    activity = activity.model_copy(
                        update={
                            "estimated_end_time": "23:59",
                            "estimated_duration_minutes": 1439 - start,
                        }
                    )
                    records.append(
                        RepairRecord(
                            "late_evening_end_clamp",
                            ["days", day_index, "activities", act_index, "estimated_end_time"],
                        )
                    )
                    changed = True
                    clamped = True
                    activities.append(activity)
                    continue
            if elapsed is not None and elapsed != activity.estimated_duration_minutes:
                arrival_time = (
                    _supported_arrival_clock(days, day_index, act_index)
                    if allow_clock_changes
                    else None
                )
                if arrival_time is not None:
                    field, repair = "estimated_end_time", "transport_arrival_clock"
                    activity = activity.model_copy(update={field: arrival_time})
                else:
                    field, repair = "estimated_duration_minutes", "activity_duration"
                    activity = activity.model_copy(update={field: elapsed})
                records.append(
                    RepairRecord(repair, ["days", day_index, "activities", act_index, field])
                )
                changed = True
            activities.append(activity)
        if changed:
            warnings = (
                [
                    *day.warnings,
                    "Adjusted past-midnight activity end time to 23:59 "
                    "to stay within the local day.",
                ]
                if clamped
                else day.warnings
            )
            updated_days.append(
                day.model_copy(update={"activities": activities, "warnings": warnings})
            )
        else:
            updated_days.append(day)
    return updated_days


def _remove_zero_duration_placeholders(
    days: list[ItineraryDay], records: list[RepairRecord]
) -> tuple[list[ItineraryDay], bool]:
    if not days:
        return days, False
    prior_schedule = check_schedule(days)
    offset = initial_utc_offset(days)
    last_arrival_day = len(days) - 1
    updated_days: list[ItineraryDay] = []
    removed_any = False

    for day_index, day in enumerate(days):
        kept: list[Activity] = []
        removed_here = False
        for act_index, activity in enumerate(day.activities):
            error = activity_timing_error(activity, day_index, offset, last_arrival_day)
            if error is None:
                _, _, _, _, _, next_offset = (
                    "",
                    "",
                    0,
                    0,
                    day_index,
                    activity.timing.end_utc_offset_minutes if activity.timing else offset,
                )
                offset = next_offset
                kept.append(activity)
                continue
            code, _, start, end, arrival, next_offset = error
            text = " ".join([activity.name, activity.description])
            is_zero_elapsed = (
                code == "activity_duration"
                and end - start == 0
                and arrival == day_index
                and activity.estimated_duration_minutes == 1
                and not activity.mandatory
                and activity.destination_id is None
                and activity.activity_type != "sightseeing"
            )
            removable_marker = is_zero_elapsed and (
                (
                    activity.activity_type in {"rest", "leisure"}
                    and bool(_ZERO_DURATION_PLACEHOLDER_RE.search(text))
                )
                or (
                    activity.activity_type == "transportation"
                    and day_index in prior_schedule.overnight_arrivals
                    and (
                        bool(_ZERO_DURATION_ARRIVAL_RE.search(activity.name))
                        or bool(_ZERO_DURATION_PLACEHOLDER_RE.search(text))
                    )
                )
            )
            if removable_marker:
                records.append(
                    RepairRecord(
                        "zero_duration_placeholder_removed",
                        ["days", day_index, "activities", act_index],
                    )
                )
                removed_here = True
                removed_any = True
                continue
            offset = next_offset
            kept.append(activity)
        if removed_here:
            updated_days.append(
                day.model_copy(
                    update={
                        "activities": kept,
                        "warnings": [
                            *day.warnings,
                            "Removed a zero-elapsed arrival or end-of-trip placeholder "
                            "because the schedule already covers arrival.",
                        ],
                    }
                )
            )
        else:
            updated_days.append(day)
    return updated_days, removed_any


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
    if re.fullmatch(
        r"(?:the |a |an )?(?:local |nearby |city |morning |afternoon |evening )?"
        r"(?:market|museum|park|area|neighborhood|neighbourhood|shops|sights|"
        r"attractions|city|town|downtown|free time|shopping|sightseeing|tour|walk|stroll)",
        raw_name,
        re.I,
    ):
        return None

    itinerary_places = {
        part
        for item in destinations
        for field in (item.city, item.region, item.country)
        if field
        for part in label_key(field)
    }

    # A location must identify either a known city or a structured place inside a requested country.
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

    city_name: str | None = None
    region_name: str | None = None
    country_name: str | None = None
    if len(cities) == 1:
        city = cities[0]
        if parent is not None and parent.destination_type == "city" and parent is not city:
            return None
        city_key = label_key(city.city or "")[0]
        if city_key in names or names & {
            key[0]
            for item in destinations
            if item.destination_type in {"city", "region"}
            and (key := label_key(item.recognized_name or ""))
        }:
            return None
        if parent is not None and not _compatible_parent(parent, city):
            return None
        known_geo = _item_geography(city)
        geographic_parts = location[1:] if location[0] in names and len(location) >= 2 else location
        conflicting = (set(geographic_parts) & itinerary_places) - known_geo - names
        if conflicting or city_key not in geographic_parts:
            return None
        country_parts = label_key(city.country or "")
        if (
            len(location) >= 2
            and location[-1] in itinerary_places
            and location[-1] not in known_geo
        ):
            return None
        if (
            len(location) >= 2
            and country_parts
            and location[-1] != city_key
            and location[-1] not in known_geo
        ):
            return None
        city_name, region_name, country_name = city.city, city.region, city.country
    elif (
        not cities
        and parent is not None
        and parent.destination_type == "city"
        and parent.city
        and parent.country
        and not parent.uncertainty
    ):
        known_geo = _item_geography(parent)
        conflicting = (set(location) & itinerary_places) - known_geo - names
        if conflicting or not (
            (len(location) == 1 and location[0] in names) or location[-1] in known_geo
        ):
            return None
        city_name, region_name, country_name = parent.city, parent.region, parent.country
    elif (
        parent is not None
        and parent.destination_type == "region"
        and parent.country
        and not parent.uncertainty
        and len(location) >= 2
        and location[-1] == label_key(parent.country)[0]
    ):
        raw_parts = [part.strip() for part in activity.location.split(",") if part.strip()]
        inferred_city = raw_parts[-2] if len(raw_parts) >= 2 else ""
        inferred_city_key = label_key(inferred_city)[0] if label_key(inferred_city) else ""
        if (
            not inferred_city_key
            or (len(location) >= 3 and inferred_city_key in names)
            or (set(location) & itinerary_places)
            - {label_key(parent.country)[0], inferred_city_key}
            - names
        ):
            return None
        city_name, region_name, country_name = inferred_city, None, parent.country
    else:
        return None

    identifier = f"visit-{activity.activity_id}"
    if any(item.destination_id == identifier for item in destinations):
        return None
    place = Destination(
        destination_id=identifier,
        original_destination=None,
        recognized_name=raw_name.split(",")[0],
        destination_type="attraction",
        city=city_name,
        region=region_name,
        country=country_name,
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


def _attempt_day_reconciliation(
    day: ItineraryDay,
    day_index: int,
    initial_cursor: int,
    night_restrictions: tuple[bool, bool],
) -> tuple[ItineraryDay, list[RepairRecord]] | None:
    no_night, no_night_driving = night_restrictions
    cursor = initial_cursor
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
                or _FIXED_TIME_PHRASE_RE.search(text)
                or (
                    activity.activity_type == "transportation"
                    and (
                        not _LOCAL_TRANSFER_RE.search(activity.name)
                        or _INTERCITY_LEG_RE.search(activity.name)
                    )
                )
            ):
                return None
            # Preserve duration and later start times wherever possible.
            start = cursor
            end = start + activity.estimated_duration_minutes
            if end == 1440 and 1439 - start >= 15:
                end = 1439
                activity = activity.model_copy(update={"estimated_duration_minutes": 1439 - start})
            if end >= 1440:
                return None
            if activity.activity_type == "transportation":
                is_drive = bool(_DRIVING_TEXT_RE.search(f"{activity.name} {activity.description}"))
                if (no_night or (no_night_driving and is_drive)) and (
                    start < 360 or start >= 1320 or end < 360 or end > 1320
                ):
                    return None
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
    if not day_changes:
        return None
    updated_day = day.model_copy(
        update={
            "activities": activities,
            "warnings": [
                *day.warnings,
                "Estimated activities were adjusted to avoid overlapping time slots. "
                "Confirm transfer buffers and attraction opening times.",
            ],
        }
    )
    return updated_day, day_changes


def _reconcile_schedule(
    days: list[ItineraryDay],
    records: list[RepairRecord],
    night_restrictions: tuple[bool, bool] = (False, False),
) -> list[ItineraryDay]:
    """Fit estimated activities into each conflicting day without moving fixed legs."""
    schedule = check_schedule(days)
    if not schedule.conflicts:
        return days
    updated = list(days)
    changes: list[RepairRecord] = []
    conflict_days = sorted(
        {
            issue.path[1]
            for issue in schedule.issues
            if issue.code == "activity_overlap"
            and len(issue.path) >= 2
            and isinstance(issue.path[1], int)
        }
    )
    for day_index in conflict_days:
        current_schedule = check_schedule(updated)
        day = updated[day_index]
        if not day.activities:
            continue
        arrival = current_schedule.overnight_arrivals.get(day_index)
        arrival_conflict = (
            arrival is not None and clock_minutes(day.activities[0].estimated_start_time) < arrival
        )
        candidate_cursors: list[int] = []
        if arrival is not None and arrival_conflict:
            candidate_cursors = [arrival + 30, arrival]
        else:
            candidate_cursors = [arrival or 0]

        before_day_issues = sum(
            1
            for issue in current_schedule.issues
            if len(issue.path) >= 2 and issue.path[1] == day_index
        )
        for cursor in candidate_cursors:
            attempt = _attempt_day_reconciliation(day, day_index, cursor, night_restrictions)
            if attempt is None:
                continue
            candidate_day, day_changes = attempt
            trial = list(updated)
            trial[day_index] = candidate_day
            after_schedule = check_schedule(trial)
            day_issues_after = [
                issue
                for issue in after_schedule.issues
                if len(issue.path) >= 2 and issue.path[1] == day_index
            ]
            structural_errors = [
                issue for issue in after_schedule.issues if issue.code in _STRUCTURAL_SCHEDULE_CODES
            ]
            if (
                not day_issues_after
                and len(day_issues_after) < before_day_issues
                and len(structural_errors)
                <= sum(
                    1
                    for issue in current_schedule.issues
                    if issue.code in _STRUCTURAL_SCHEDULE_CODES
                )
            ):
                updated = trial
                changes.extend(day_changes)
                break
    if not changes:
        return days
    records.extend(changes)
    return updated


def _clear_transit_lodging(
    days: list[ItineraryDay], records: list[RepairRecord]
) -> list[ItineraryDay]:
    """An objectively timed transit night cannot be counted as a hotel stay."""
    schedule = check_schedule(days)
    if any(issue.code in _STRUCTURAL_SCHEDULE_CODES for issue in schedule.issues):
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


def _restore_explicit_lodging_location(
    days: list[ItineraryDay], records: list[RepairRecord]
) -> list[ItineraryDay]:
    """Restore omitted location metadata only for an already stated lodging plan."""
    schedule = check_schedule(days)
    if any(issue.code in _STRUCTURAL_SCHEDULE_CODES for issue in schedule.issues):
        return days
    updated = list(days)
    for index, day in enumerate(days[:-1]):
        if day.overnight_location or day.accommodation is None or index in schedule.transit_nights:
            continue
        location = label_key(day.ending_location)
        area = label_key(day.accommodation.area or "")
        if (
            not location
            or not area
            or not labels_connected(day.ending_location, days[index + 1].starting_location)
        ):
            continue
        if (
            area != location
            and area != (location[0],)
            and area[-1] != location[0]
            and not labels_connected(day.accommodation.area or "", day.ending_location)
        ):
            continue
        updated[index] = day.model_copy(update={"overnight_location": day.ending_location})
        records.append(
            RepairRecord("overnight_location_metadata", ["days", index, "overnight_location"])
        )
    return updated


def _image_hint_valid(item: Destination) -> bool:
    hint = item.image_search
    if hint is None:
        return True
    required = (
        (item.recognized_name, hint.attraction_name),
        (item.city, hint.city),
        (item.country, hint.country),
        (item.region, hint.region),
    )
    if any(
        expected and (not actual or label_key(expected) != label_key(actual))
        for expected, actual in required
    ):
        return False
    folded_query = fold_text(hint.query)
    for term in (hint.attraction_name, hint.city, hint.country):
        parts = label_key(term)
        if not parts:
            continue
        for part in parts:
            phrase = r"\s+".join(re.escape(word) for word in part.split())
            if not re.search(rf"(?<!\w){phrase}(?!\w)", folded_query):
                return False
    return True


def _repair_image_hints(
    destinations: list[Destination],
    records: list[RepairRecord],
) -> list[Destination]:
    updated: list[Destination] = []
    for index, item in enumerate(destinations):
        if (
            item.destination_type == "attraction"
            and item.recognized_name
            and item.city
            and item.country
            and not item.uncertainty
            and item.image_search is not None
            and not _image_hint_valid(item)
        ):
            hint = canonical_image_hint(item)
            if hint is not None:
                updated.append(
                    item.model_copy(update={"image_search": ImageSearchHint.model_validate(hint)})
                )
                records.append(RepairRecord("image_hint", ["destinations", index, "image_search"]))
                continue
        updated.append(item)
    return updated


def _repair_ordered_regions(
    overview: TripOverview,
    requirements: NormalizedTravelRequirements,
    records: list[RepairRecord],
) -> TripOverview:
    cleaned: list[str] = []
    for region in overview.ordered_regions:
        text = " ".join(region.split())
        if not text:
            continue
        if cleaned and (
            label_key(cleaned[-1]) == label_key(text) or labels_connected(cleaned[-1], text)
        ):
            if len(label_key(text)) > len(label_key(cleaned[-1])):
                cleaned[-1] = text
            continue
        cleaned.append(text)

    origin = overview.starting_location
    destination_end = overview.ending_location
    requested_labels = requirements.destinations
    origin_requested = any(labels_connected(origin, label) for label in requested_labels)
    end_requested = any(labels_connected(destination_end, label) for label in requested_labels)

    if cleaned and not origin_requested and labels_connected(cleaned[0], origin):
        cleaned.pop(0)
    if cleaned and not end_requested and labels_connected(cleaned[-1], destination_end):
        cleaned.pop()

    if cleaned == overview.ordered_regions:
        return overview
    records.append(RepairRecord("ordered_regions", ["trip_overview", "ordered_regions"]))
    return overview.model_copy(update={"ordered_regions": cleaned})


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
