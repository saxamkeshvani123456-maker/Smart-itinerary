import re
from collections import Counter
from collections.abc import Iterator
from datetime import date, timedelta
from unicodedata import normalize

from app.itinerary.generation_profile import MAX_ITINERARY_DAYS
from app.itinerary.provenance import (
    candidate_ref,
    fold_text,
    identity_matches,
    jaipur_fort_identity,
    jaipur_fort_matches,
    request_destinations,
)
from app.itinerary.provenance import label_key as _key
from app.itinerary.provenance import labels_connected as _connected
from app.itinerary.report import (
    IssueArea,
    ItineraryIssue,
    ItineraryValidationReport,
    ValidationMetrics,
)
from app.itinerary.schedule import check_schedule, clock_minutes
from app.itinerary.schemas import Activity, Destination, ItineraryResult, TripOverview
from app.travel.schemas import NormalizedTravelRequirements

FINANCIAL_FIELD = re.compile(
    r"[$€£₹]\s*[0-9]|\b(?:USD|EUR|INR|GBP)\s*[0-9]|\b[0-9]+\s*(?:USD|EUR|INR|GBP)\b",
    re.IGNORECASE,
)
BOOKING_CLAIM = re.compile(
    r"\b(?:booking|reservation|room|seats?|tickets?|availability)\s+"
    r"(?:(?:is|are|has been|have been)\s+)?(?:confirmed|guaranteed)\b|"
    r"\b(?:confirmed|guaranteed)\s+(?:booking|reservation|availability)\b",
    re.IGNORECASE,
)
DRIVING = re.compile(r"\b(?:drive|driving|by car|car transfer|road transfer|taxi)\b", re.IGNORECASE)
DRIVING_LIMIT = re.compile(
    r"\b(?:limit daily driving to|max(?:imum)? daily driving(?: time)?[: ]+)\s*"
    r"([0-9]{1,3})\s*(hours?|minutes?)\b",
    re.IGNORECASE,
)


def _contains(text: str, label: str) -> bool:
    terms = _key(label)
    folded = fold_text(text)
    for term in terms:
        phrase = r"\s+".join(re.escape(word) for word in term.split())
        if not re.search(rf"(?<!\w){phrase}(?!\w)", folded):
            return False
    return bool(terms)


def _flag(
    issues: list[ItineraryIssue],
    code: str,
    path: list[str | int],
    message: str,
    area: IssueArea = "internal",
    *,
    activity_id: str | None = None,
    destination_id: str | None = None,
    warning: bool = False,
    correctable: bool = True,
) -> None:
    issues.append(
        ItineraryIssue(
            code=code,
            path=path,
            message=message,
            area=area,
            activity_id=activity_id,
            destination_id=destination_id
            if destination_id and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,96}", destination_id)
            else None,
            severity="warning" if warning else "error",
            auto_correctable=correctable and not warning,
        )
    )


def _check_dates(
    plan: ItineraryResult,
    overview: TripOverview,
    requirements: NormalizedTravelRequirements,
    metrics: ValidationMetrics,
    issues: list[ItineraryIssue],
) -> None:
    days = overview.duration_days
    if days > MAX_ITINERARY_DAYS:
        _flag(
            issues,
            "duration_unsupported",
            ["trip_overview", "duration_days"],
            f"A single draft supports at most {MAX_ITINERARY_DAYS} days.",
            "request",
            correctable=requirements.trip_duration_days is not None,
        )
    if requirements.trip_duration_days is not None and days != requirements.trip_duration_days:
        _flag(
            issues,
            "requested_duration",
            ["trip_overview", "duration_days"],
            "Preserve the requested or derived inclusive duration.",
            "request",
        )
    if days != len(plan.days):
        _flag(issues, "day_count", ["days"], "The schedule must contain one entry per trip day.")

    start, end = requirements.start_date, requirements.end_date
    expected_dates: list[date | None]
    date_codes = {"invented_dates", "date_range", "daily_date"}
    duration_codes = {"duration_unsupported", "requested_duration", "day_count"}
    metrics.duration_consistent = not any(issue.code in duration_codes for issue in issues)
    if start is None and end is None:
        if overview.start_date is not None or overview.end_date is not None:
            _flag(
                issues,
                "invented_dates",
                ["trip_overview"],
                "Keep calendar dates unset when the request has no date anchor.",
                "request",
            )
        expected_dates = [None] * len(plan.days)
    else:
        try:
            if start is None:
                assert end is not None
                first = end - timedelta(days=days - 1)
            else:
                first = start
            last = first + timedelta(days=days - 1)
            expected_dates = [first + timedelta(days=index) for index in range(len(plan.days))]
        except OverflowError:
            _flag(
                issues,
                "date_range",
                ["trip_overview"],
                "The proposed duration exceeds the supported calendar range.",
                "request",
            )
            metrics.date_consistent = False
            return
        if (
            overview.start_date != first
            or overview.end_date != last
            or (end is not None and last != end)
        ):
            _flag(
                issues,
                "date_range",
                ["trip_overview"],
                "Dates must preserve the request anchors and inclusive duration.",
                "request",
            )
    for index, (day, expected) in enumerate(zip(plan.days, expected_dates, strict=True)):
        if day.date != expected:
            _flag(
                issues,
                "daily_date",
                ["days", index, "date"],
                "The day date must match its position and the request's date anchors.",
            )
    metrics.date_consistent = not any(issue.code in date_codes for issue in issues)


def _check_route(
    plan: ItineraryResult,
    overview: TripOverview,
    requirements: NormalizedTravelRequirements,
    issues: list[ItineraryIssue],
) -> None:
    if overview.traveller_count != requirements.traveller_count:
        _flag(
            issues,
            "traveller_count",
            ["trip_overview", "traveller_count"],
            "The traveller count must match the request.",
            "request",
        )
    if overview.trip_type != requirements.trip_type:
        _flag(
            issues,
            "trip_type",
            ["trip_overview", "trip_type"],
            "The trip type must match the request.",
            "request",
        )
    anchors = (
        ("starting_location", requirements.starting_location, plan.days[0].starting_location),
        ("ending_location", requirements.ending_location, plan.days[-1].ending_location),
    )
    for field, requested, scheduled in anchors:
        stated = getattr(overview, field)
        if requested is not None and _key(stated) != _key(requested):
            _flag(
                issues,
                "route_anchor",
                ["trip_overview", field],
                "Preserve the requested location label. Geographic aliases are unverified.",
                "request",
            )
        if not _connected(stated, scheduled):
            _flag(
                issues,
                "route_endpoint",
                ["days", 0 if field == "starting_location" else len(plan.days) - 1, field],
                "The schedule endpoint must agree with the trip overview.",
            )
    for index, day in enumerate(plan.days[:-1]):
        if not _connected(day.ending_location, plan.days[index + 1].starting_location):
            _flag(
                issues,
                "route_discontinuity",
                ["days", index + 1, "starting_location"],
                "The next day must continue from the preceding route endpoint.",
            )

    if requirements.trip_type == "round_trip":
        origin = requirements.starting_location
        origin_terms = _key(origin)[0]
        route: list[Activity | str] = []
        for day in plan.days:
            route.extend(day.activities)
            route.append(day.ending_location)
        last_away = max(
            (
                index
                for index, entry in enumerate(route)
                if (
                    not _connected(entry, origin)
                    if isinstance(entry, str)
                    else entry.activity_type in {"sightseeing", "leisure"}
                    and not _connected(entry.location, origin)
                )
            ),
            default=-1,
        )
        if last_away >= 0 and not any(
            isinstance(entry, Activity)
            and entry.activity_type == "transportation"
            and (
                any(
                    _contains(text, f"to {origin_terms}")
                    or _contains(text, f"for {origin_terms}")
                    or bool(
                        re.search(
                            rf"(?:->|→)\s*[^,;|]*\b{re.escape(origin_terms)}\b",
                            normalize("NFC", text).casefold(),
                        )
                    )
                    for text in (entry.name, entry.location)
                )
                or (
                    _contains(entry.location, origin_terms)
                    and re.search(
                        r"\b(?:return|back|arrive|arrival)\b",
                        f"{entry.name} {entry.description}",
                        re.IGNORECASE,
                    )
                )
            )
            for entry in route[last_away + 1 :]
        ):
            _flag(
                issues,
                "return_leg_missing",
                ["days"],
                "Schedule a return transportation leg after the final away visit.",
                "request",
            )


def _requested_records(
    plan: ItineraryResult,
    labels: list[str],
    issues: list[ItineraryIssue],
) -> dict[str, Destination]:
    requests = request_destinations(labels)
    bindings = [candidate_ref(item, requests) for item in plan.destinations]
    counts = Counter(ref for ref in bindings if ref is not None)
    supplied = Counter(
        item.request_ref for item in plan.destinations if item.request_ref is not None
    )
    requested: dict[str, Destination] = {}
    for index, (item, ref) in enumerate(zip(plan.destinations, bindings, strict=True)):
        code, field, message = "", "", ""
        if item.request_ref is not None and supplied[item.request_ref] > 1:
            code, field, message = (
                "duplicate_requested_reference",
                "request_ref",
                "A request reference can be used by only one destination.",
            )
        elif item.request_ref is not None and ref is None:
            code, field, message = (
                "invalid_requested_reference",
                "request_ref",
                "Use a server-issued reference that agrees with its original label.",
            )
        elif ref is not None and counts[ref] > 1:
            code, field, message = (
                "duplicate_requested_label",
                "original_destination",
                "Use one destination record per requested label.",
            )
        elif item.source == "requested" and ref is None:
            code, field, message = (
                "unexpected_requested_destination",
                "source",
                "Only user-entered destinations can be marked as requested.",
            )
        elif ref is not None:
            if item.source != "requested" or not item.mandatory:
                code, field, message = (
                    "requested_destination_downgraded",
                    "source" if item.source != "requested" else "mandatory",
                    "A bound requested destination must be marked as requested and mandatory.",
                )
            elif item.original_destination is None:
                code, field, message = (
                    "requested_label_missing",
                    "original_destination",
                    "Preserve the original label from the normalized request.",
                )
            else:
                requested[ref] = item
        if code:
            _flag(
                issues,
                code,
                ["destinations", index, field],
                message,
                "request",
                destination_id=item.destination_id,
            )
    return requested


def _check_destinations(
    plan: ItineraryResult,
    requirements: NormalizedTravelRequirements,
    metrics: ValidationMetrics,
    issues: list[ItineraryIssue],
    requested: dict[str, Destination],
) -> None:
    by_id = {item.destination_id: item for item in plan.destinations}
    ids = Counter(item.destination_id for item in plan.destinations)

    trace: list[tuple[str, Activity | None]] = []
    for day in plan.days:
        trace.append((day.starting_location, None))
        trace.extend(
            (activity.location, activity)
            for activity in day.activities
            if activity.activity_type != "transportation"
        )
        trace.append((day.ending_location, None))
    visit_positions: list[int] = []

    for index, label in enumerate(requirements.destinations):
        path: list[str | int] = ["normalized_requirements", "destinations", index]
        item = requested.get(f"req-{index + 1}")
        if item is None:
            _flag(
                issues,
                "requested_destination_missing",
                path,
                "A requested destination needs a record with its original label.",
                "request",
            )
            continue
        if item.destination_type == "attraction":
            metrics.recognized_mandatory_attractions += 1
        if not item.recognized_name or item.destination_type == "unknown" or item.uncertainty:
            _flag(
                issues,
                "destination_identity_unresolved",
                path,
                "The requested identity is unresolved. Clarify it before claiming coverage.",
                "request",
                destination_id=item.destination_id,
            )
            continue
        if not identity_matches(item, label):
            _flag(
                issues,
                "destination_label_unresolved",
                path,
                "The recognized name or geography does not establish the original label.",
                "request",
                destination_id=item.destination_id,
            )
            continue
        if item.destination_type == "attraction":
            name = item.recognized_name
            position = next(
                (
                    i
                    for i, (location, activity) in enumerate(trace)
                    if activity is not None
                    and activity.activity_type == "sightseeing"
                    and activity.mandatory
                    and activity.destination_id == item.destination_id
                    and (
                        _connected(location, name)
                        or jaipur_fort_matches(item, location)
                        or (item.city and _connected(location, item.city))
                    )
                ),
                None,
            )
            if position is None:
                _flag(
                    issues,
                    "mandatory_visit_missing",
                    path,
                    "Schedule a mandatory sightseeing visit at the attraction or its known city.",
                    "request",
                    destination_id=item.destination_id,
                )
                continue
            metrics.scheduled_mandatory_attractions += 1
        else:
            place = item.city if item.destination_type == "city" else item.region
            names = [item.recognized_name, label]
            if place and _connected(place, item.recognized_name):
                names.append(place)
            position = next(
                (
                    i
                    for i, (location, activity) in enumerate(trace)
                    if any(_connected(name, location) for name in names)
                    or (
                        activity is not None
                        and activity.activity_type == "sightseeing"
                        and (visited := by_id.get(activity.destination_id or "")) is not None
                        and visited.destination_type == "attraction"
                        and not visited.uncertainty
                        and (
                            any(
                                _connected(location, name)
                                for name in (visited.recognized_name, visited.city)
                                if name
                            )
                            or (
                                item.destination_type == "region"
                                and visited.country is not None
                                and _key(item.recognized_name) == _key(visited.country)
                            )
                        )
                        and any(
                            _connected(name, geography)
                            for name in names
                            for geography in (visited.city, visited.region, visited.country)
                            if geography
                        )
                    )
                ),
                None,
            )
            if position is None:
                _flag(
                    issues,
                    "required_stop_unscheduled",
                    path,
                    "Represent the requested city or region in a scheduled stop.",
                    "request",
                )
                continue
        metrics.covered_destinations += 1
        visit_positions.append(position)

    if re.search(
        r"\b(?:keep|preserve|follow|visit in)\s+(?:the\s+)?"
        r"(?:listed|given|requested|input)\s+order\b",
        requirements.special_instructions or "",
        re.IGNORECASE,
    ) and visit_positions != sorted(visit_positions):
        _flag(
            issues,
            "destination_order",
            ["days"],
            "The scheduled stops must follow the explicitly requested order.",
            "request",
        )

    encountered: dict[tuple[str, ...], list[Destination]] = {}
    for index, item in enumerate(plan.destinations):
        dest_path: list[str | int] = ["destinations", index]
        if not item.destination_id.strip() or ids[item.destination_id] > 1:
            _flag(issues, "destination_id", dest_path, "Destination identifiers must be unique.")
        for ref in item.associated_attraction_ids:
            target = by_id.get(ref)
            if target is None or target.destination_type != "attraction" or target is item:
                _flag(
                    issues,
                    "attraction_reference",
                    dest_path + ["associated_attraction_ids"],
                    "An associated attraction must point to a listed attraction.",
                )
        if item.destination_type == "attraction" and item.recognized_name:
            key = (
                ("amer fort", "jaipur")
                if jaipur_fort_identity(item)
                else _key(item.recognized_name)
            )
            matches = encountered.setdefault(key, [])
            if any(_same_attraction(item, other) for other in matches):
                _flag(
                    issues,
                    "duplicate_attraction",
                    dest_path,
                    "List each identified attraction once.",
                )
            matches.append(item)
        _check_image_hint(item, dest_path, issues)

    seen_activities: set[str] = set()
    for day_index, day in enumerate(plan.days):
        for index, activity in enumerate(day.activities):
            activity_path: list[str | int] = ["days", day_index, "activities", index]
            if (
                activity.activity_id in seen_activities
                or activity.activity_id != f"d{day.day_number}-a{index + 1}"
            ):
                _flag(
                    issues,
                    "activity_id",
                    activity_path,
                    "Use unique positional activity IDs.",
                    activity_id=activity.activity_id,
                )
            seen_activities.add(activity.activity_id)
            if activity.activity_type == "transportation":
                flight_text = " ".join([activity.name, activity.description, *activity.assumptions])
                if (
                    re.search(r"\b(?:flight|fly|flying)\b", flight_text, re.IGNORECASE)
                    and re.search(
                        r"\b(?:connect(?:ing|ion|ions) flights?|flight connections?|"
                        r"connections? (?:assumed|required|needed))\b",
                        flight_text,
                        re.IGNORECASE,
                    )
                    and not re.search(
                        r"\b(?:via|connect(?:ing|ion|ions)? (?:at|in|through)|layover (?:at|in))"
                        r"\s+(?!(?:an?|the|possible|unknown|unspecified)\b)\w+",
                        flight_text,
                        re.IGNORECASE,
                    )
                    and sum(
                        other.activity_type == "transportation"
                        and bool(re.search(r"\b(?:flight|fly|flying)\b", other.name, re.IGNORECASE))
                        for other in day.activities
                    )
                    == 1
                ):
                    _flag(
                        issues,
                        "flight_connection_unspecified",
                        activity_path,
                        "Show the proposed connecting gateway and separate flight legs "
                        "with transfer buffers. Mark availability as unverified.",
                        "uncertainty",
                        activity_id=activity.activity_id,
                        warning=True,
                    )
                if (
                    re.search(r"\b(?:flight|fly|flying)\b", flight_text, re.IGNORECASE)
                    and re.search(
                        r"\b(?:direct|non[- ]?stop)\s+"
                        r"(?:international\s+|overnight\s+|regional\s+|domestic\s+)?flights?\b",
                        flight_text,
                        re.IGNORECASE,
                    )
                    and not re.search(
                        r"\b(?:no|not|without|lacks?|lack\s+of|missing|absent|unlikely|"
                        r"unavailable|rare|instead\s+of|rather\s+than|avoid(?:ing)?|none|"
                        r"neither|cannot|can't|unverified|indicative|if\s+available|"
                        r"subject\s+to\s+(?:availability|airline|schedule)|"
                        r"confirm\s+(?:with\s+airline|schedule|availability|direct)|"
                        r"verify\s+(?:with\s+airline|schedule|availability)|"
                        r"requir(?:es?|ing)\s+confirmation)\b",
                        flight_text,
                        re.IGNORECASE,
                    )
                ):
                    _flag(
                        issues,
                        "unverified_flight_claim",
                        activity_path,
                        "Do not assert direct or nonstop flights without verified airline "
                        "schedules; present indicative hub connections requiring confirmation.",
                        "internal",
                        activity_id=activity.activity_id,
                    )
            target = by_id.get(activity.destination_id or "")
            if activity.destination_id is not None and target is None:
                _flag(
                    issues,
                    "destination_reference",
                    activity_path + ["destination_id"],
                    "The activity must reference a listed destination.",
                    activity_id=activity.activity_id,
                )
            if activity.activity_type == "sightseeing" and (
                target is None or target.destination_type != "attraction"
            ):
                _flag(
                    issues,
                    "sightseeing_reference",
                    activity_path + ["destination_id"],
                    "Link sightseeing to a listed attraction.",
                    activity_id=activity.activity_id,
                )


def _same_attraction(first: Destination, second: Destination) -> bool:
    if jaipur_fort_identity(first) and jaipur_fort_identity(second):
        return True
    geography = [
        (a, b)
        for a, b in zip(
            (first.city, first.region, first.country),
            (second.city, second.region, second.country),
            strict=True,
        )
        if a and b
    ]
    return bool(first.city and second.city and geography) and all(
        _key(a) == _key(b) for a, b in geography
    )


def _check_image_hint(
    item: Destination,
    path: list[str | int],
    issues: list[ItineraryIssue],
) -> None:
    hint = item.image_search
    if item.destination_type != "attraction":
        return
    if hint is None:
        if item.city and item.country and item.recognized_name and not item.uncertainty:
            _flag(
                issues,
                "image_hint_missing",
                path + ["image_search"],
                "This attraction could use a geographic image search hint.",
                "uncertainty",
                warning=True,
            )
        return
    required = (
        (item.recognized_name, hint.attraction_name),
        (item.city, hint.city),
        (item.country, hint.country),
        (item.region, hint.region),
    )
    if any(
        expected and (not actual or _key(expected) != _key(actual)) for expected, actual in required
    ) or not all(
        _contains(hint.query, term) for term in (hint.attraction_name, hint.city, hint.country)
    ):
        _flag(
            issues,
            "image_hint_mismatch",
            path + ["image_search"],
            "The image hint must use consistent attraction and geographic search terms.",
        )


def _check_lodging(
    plan: ItineraryResult,
    overview: TripOverview,
    requirements: NormalizedTravelRequirements,
    transit_nights: set[int],
    issues: list[ItineraryIssue],
) -> None:
    count = 0
    for index, day in enumerate(plan.days):
        path: list[str | int] = ["days", index]
        if day.overnight_location:
            count += 1
            if index == len(plan.days) - 1:
                _flag(
                    issues,
                    "overnight_outside_trip",
                    path + ["overnight_location"],
                    "The last overnight stay must be followed by a day within the trip.",
                )
            if not _connected(day.overnight_location, day.ending_location) or (
                index + 1 < len(plan.days)
                and not _connected(day.overnight_location, plan.days[index + 1].starting_location)
            ):
                _flag(
                    issues,
                    "overnight_location",
                    path + ["overnight_location"],
                    "The overnight location must connect the adjacent days.",
                )
        if index in transit_nights and (day.overnight_location or day.accommodation):
            _flag(
                issues,
                "lodging_during_transit",
                path,
                "A night in continuing transportation cannot also be a lodging night.",
            )
        if (
            index < len(plan.days) - 1
            and index not in transit_nights
            and not day.overnight_location
        ):
            _flag(
                issues,
                "overnight_missing",
                path + ["overnight_location"],
                "State the overnight location or show overnight transportation.",
            )
        if day.accommodation and not day.overnight_location:
            _flag(
                issues,
                "accommodation_without_stay",
                path + ["accommodation"],
                "Lodging suggestions require an overnight location.",
            )
        if (
            day.overnight_location
            and requirements.accommodation != "auto"
            and (
                day.accommodation is None
                or day.accommodation.preference != requirements.accommodation
            )
        ):
            _flag(
                issues,
                "accommodation_preference",
                path + ["accommodation"],
                "Preserve the requested accommodation preference.",
                "request",
            )
    if count != overview.overnight_stays:
        _flag(
            issues,
            "overnight_count",
            ["trip_overview", "overnight_stays"],
            "The overnight count must match the days with an overnight location.",
        )


def _text_paths(value: object, path: list[str | int]) -> Iterator[tuple[list[str | int], str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, child in value.items():
            if key != "original_destination":
                yield from _text_paths(child, [*path, key])
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _text_paths(child, [*path, index])


def _check_claims(plan: ItineraryResult, issues: list[ItineraryIssue]) -> None:
    for path, text in _text_paths(plan.model_dump(mode="python"), []):
        if FINANCIAL_FIELD.search(text):
            _flag(issues, "financial_content", path, "Remove financial amounts from the plan.")
        for claim in BOOKING_CLAIM.finditer(text):
            prefix = text[max(0, claim.start() - 28) : claim.start()]
            if not re.search(r"\b(?:no|not|without|avoid)\b[^.!?;]*$", prefix, re.IGNORECASE):
                _flag(
                    issues,
                    "booking_claim",
                    path,
                    "Remove unverified booking or availability claims.",
                )
                break


def _check_preferences(
    plan: ItineraryResult,
    requirements: NormalizedTravelRequirements,
    issues: list[ItineraryIssue],
) -> None:
    text = ". ".join([*requirements.avoid_preferences, requirements.special_instructions or ""])
    if not requirements.avoid_preferences and not requirements.special_instructions:
        return
    for field, value in (
        ("avoid_preferences", requirements.avoid_preferences),
        ("special_instructions", requirements.special_instructions),
    ):
        if value:
            _flag(
                issues,
                "preference_verification_limited",
                ["normalized_requirements", field],
                "Only supported objective restrictions can be checked independently.",
                "uncertainty",
                warning=True,
            )

    no_night = re.search(
        r"\b(?:no|avoid)\s+(?:any\s+)?(?:night(?:time)?|overnight)\s+travel\b",
        text,
        re.IGNORECASE,
    ) or any(
        option.casefold() in {"night travel", "overnight travel"}
        for option in requirements.avoid_preferences
    )
    no_night_driving = re.search(
        r"\b(?:no|avoid)\s+(?:any\s+)?(?:night(?:time)?|overnight)\s+driving\b",
        text,
        re.IGNORECASE,
    ) or any(
        option.casefold() in {"night driving", "overnight driving"}
        for option in requirements.avoid_preferences
    )
    limit = DRIVING_LIMIT.search(text)
    driving_cap = (
        int(limit[1]) * (60 if limit[2].lower().startswith("hour") else 1) if limit else None
    )
    for day_index, day in enumerate(plan.days):
        driving = 0
        for index, item in enumerate(day.activities):
            if item.activity_type != "transportation":
                continue
            start = clock_minutes(item.estimated_start_time)
            end = clock_minutes(item.estimated_end_time)
            timing = item.timing
            overnight = (
                end <= start
                if timing is None
                else timing.end_day_offset != 0
                and timing.start_utc_offset_minutes == timing.end_utc_offset_minutes
            )
            drive = bool(DRIVING.search(f"{item.name} {item.description}"))
            if drive and not overnight:
                driving += item.estimated_duration_minutes
            if (no_night or (no_night_driving and drive)) and (
                start < 360 or start >= 1320 or end < 360 or end > 1320 or overnight
            ):
                _flag(
                    issues,
                    "night_travel",
                    ["days", day_index, "activities", index],
                    "The transport conflicts with the explicit night-travel restriction.",
                    "request",
                    activity_id=item.activity_id,
                )
        if driving_cap is not None and driving > driving_cap:
            _flag(
                issues,
                "daily_driving_limit",
                ["days", day_index, "activities"],
                "Identified driving activities exceed the stated daily driving limit.",
                "request",
            )


def validate_itinerary(
    plan: ItineraryResult,
    requirements: NormalizedTravelRequirements,
) -> ItineraryValidationReport:
    """Compare independently parsed output with the normalized request."""
    issues: list[ItineraryIssue] = []
    metrics = ValidationMetrics(requested_destinations=len(requirements.destinations))
    _check_claims(plan, issues)
    requested = _requested_records(plan, requirements.destinations, issues)
    overview = plan.trip_overview
    if plan.planning_status != "draft":
        return ItineraryValidationReport(
            internal_consistency="failed"
            if any(i.area == "internal" for i in issues)
            else "not_applicable",
            request_constraints="failed"
            if any(i.area == "request" for i in issues)
            else "not_applicable",
            issues=issues,
            metrics=metrics,
        )
    assert overview is not None
    schedule = check_schedule(plan.days)
    issues.extend(schedule.issues)
    metrics.schedule_conflicts = schedule.conflicts
    _check_dates(plan, overview, requirements, metrics, issues)
    _check_route(plan, overview, requirements, issues)
    _check_destinations(plan, requirements, metrics, issues, requested)
    _check_lodging(plan, overview, requirements, schedule.transit_nights, issues)
    _check_preferences(plan, requirements, issues)
    return ItineraryValidationReport(
        internal_consistency="failed" if any(i.area == "internal" for i in issues) else "passed",
        request_constraints=(
            "failed"
            if any(i.area == "request" for i in issues)
            else "partially_checked"
            if requirements.avoid_preferences or requirements.special_instructions
            else "passed"
        ),
        issues=issues,
        metrics=metrics,
    )
