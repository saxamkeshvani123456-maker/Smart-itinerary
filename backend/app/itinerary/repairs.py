import re

from app.itinerary.provenance import label_key
from app.itinerary.schedule import check_schedule, clock_minutes
from app.itinerary.schemas import Activity, Destination, ItineraryResult
from app.travel.schemas import NormalizedTravelRequirements


def repair_draft(
    plan: ItineraryResult, requirements: NormalizedTravelRequirements
) -> ItineraryResult:
    if plan.planning_status != "draft":
        return plan
    by_id = {item.destination_id: item for item in plan.destinations}
    attractions = [
        item
        for item in plan.destinations
        if item.destination_type == "attraction" and item.recognized_name and not item.uncertainty
    ]
    days = []
    for day in plan.days:
        activities = [
            _link_sightseeing(activity, by_id, attractions) for activity in day.activities
        ]
        days.append(day.model_copy(update={"activities": activities}))
    linked = plan.model_copy(update={"days": days})
    if requirements.special_instructions or requirements.avoid_preferences:
        return linked
    return _shift_rest(linked)


def _link_sightseeing(
    activity: Activity,
    by_id: dict[str, Destination],
    attractions: list[Destination],
) -> Activity:
    if activity.activity_type != "sightseeing":
        return activity
    parent = by_id.get(activity.destination_id or "")
    if activity.destination_id is not None and (
        parent is None
        or parent.destination_type not in {"city", "region"}
        or not parent.recognized_name
        or parent.uncertainty
    ):
        return activity
    name = label_key(re.sub(r"^(?:visit|explore)\s+", "", activity.name.strip(), flags=re.I))
    location = label_key(activity.location)
    candidates = []
    for item in attractions:
        recognized = label_key(item.recognized_name or "")
        if (
            not recognized
            or not location
            or (
                name != recognized and not (name == recognized[:1] and location[0] == recognized[0])
            )
        ):
            continue
        geography = {
            part
            for field in (item.city, item.region, item.country)
            if field
            for part in label_key(field)
        }
        if location[0] not in set(recognized) | set(label_key(item.city or "")):
            continue
        if not set(location) <= set(recognized) | geography:
            continue
        if (
            parent
            and label_key(parent.recognized_name or "")[:1]
            != label_key((item.city if parent.destination_type == "city" else item.region) or "")[
                :1
            ]
        ):
            continue
        candidates.append(item)
    if len(candidates) == 1:
        return activity.model_copy(update={"destination_id": candidates[0].destination_id})
    return activity


def _shift_rest(plan: ItineraryResult) -> ItineraryResult:
    issues = check_schedule(plan.days).issues
    if len(issues) != 1 or issues[0].code != "activity_overlap":
        return plan
    day_index, index = issues[0].path[1], issues[0].path[3]
    assert isinstance(day_index, int) and isinstance(index, int)
    day = plan.days[day_index]
    if not 0 < index < len(day.activities) - 1:
        return plan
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
        return plan
    start = clock_minutes(before.estimated_end_time)
    end = start + rest.estimated_duration_minutes
    if not 0 < start - clock_minutes(rest.estimated_start_time) <= 5:
        return plan
    if end > clock_minutes(after.estimated_start_time):
        return plan
    activities = list(day.activities)
    activities[index] = rest.model_copy(
        update={
            "estimated_start_time": f"{start // 60:02}:{start % 60:02}",
            "estimated_end_time": f"{end // 60:02}:{end % 60:02}",
        }
    )
    days = list(plan.days)
    days[day_index] = day.model_copy(update={"activities": activities})
    return plan if check_schedule(days).issues else plan.model_copy(update={"days": days})
