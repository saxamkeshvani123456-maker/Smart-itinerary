from dataclasses import dataclass

from app.itinerary.report import ItineraryIssue
from app.itinerary.schemas import Activity, ItineraryDay

DAY_MINUTES = 1440


def clock_minutes(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


@dataclass(frozen=True, slots=True)
class ScheduleCheck:
    issues: list[ItineraryIssue]
    transit_nights: set[int]
    conflicts: int


def _interval(activity: Activity, day: int, offset: int) -> tuple[int, int, int, int]:
    start = clock_minutes(activity.estimated_start_time)
    end = clock_minutes(activity.estimated_end_time)
    timing = activity.timing
    if timing is not None:
        arrival = day + timing.end_day_offset
        return (
            day * DAY_MINUTES + start - timing.start_utc_offset_minutes,
            arrival * DAY_MINUTES + end - timing.end_utc_offset_minutes,
            arrival,
            timing.end_utc_offset_minutes,
        )
    # Legacy drafts can express a same-zone overnight leg by matching its elapsed duration.
    wraps = (
        activity.activity_type == "transportation"
        and end <= start
        and DAY_MINUTES + end - start == activity.estimated_duration_minutes
    )
    arrival = day + int(wraps)
    return day * DAY_MINUTES + start - offset, arrival * DAY_MINUTES + end - offset, arrival, offset


def initial_utc_offset(days: list[ItineraryDay]) -> int:
    return next(
        (
            activity.timing.start_utc_offset_minutes
            for day in days
            for activity in day.activities
            if activity.timing is not None
        ),
        0,
    )


def activity_timing_error(
    activity: Activity, day_index: int, offset: int, last_arrival_day: int
) -> tuple[str, str, int, int, int, int] | None:
    start, end, arrival, next_offset = _interval(activity, day_index, offset)
    if (
        activity.timing is not None
        and activity.activity_type != "transportation"
        and (
            arrival != day_index
            or activity.timing.start_utc_offset_minutes != next_offset
            or next_offset != offset
        )
    ):
        return (
            "invalid_timing",
            "Only transportation may change local day or UTC offset.",
            start,
            end,
            arrival,
            next_offset,
        )
    if not 0 <= arrival <= last_arrival_day:
        return (
            "activity_outside_trip",
            "The activity ends outside the planned trip days.",
            start,
            end,
            arrival,
            next_offset,
        )
    if end <= start or end - start != activity.estimated_duration_minutes:
        return (
            "activity_duration",
            "Elapsed time must match the clocks and any day and UTC offsets.",
            start,
            end,
            arrival,
            next_offset,
        )
    return None


def resolve_activity_elapsed(
    activity: Activity, day_index: int, offset: int, last_arrival_day: int
) -> tuple[int | None, int]:
    """Return exact elapsed minutes when timing is valid and unambiguous."""
    start, end, arrival, next_offset = _interval(activity, day_index, offset)
    if (
        activity.timing is not None
        and activity.activity_type != "transportation"
        and (
            arrival != day_index
            or activity.timing.start_utc_offset_minutes != next_offset
            or next_offset != offset
        )
    ):
        return None, offset
    if not 0 <= arrival <= last_arrival_day:
        return None, offset
    elapsed = end - start
    if elapsed <= 0:
        return None, next_offset
    return elapsed, next_offset


def check_schedule(days: list[ItineraryDay]) -> ScheduleCheck:
    offset = initial_utc_offset(days)
    issues: list[ItineraryIssue] = []
    transit_nights: set[int] = set()
    conflicts = 0
    previous_start: int | None = None
    previous_end: int | None = None
    last_arrival_day = len(days) - 1

    for index, day in enumerate(days):
        if day.day_number != index + 1:
            issues.append(
                ItineraryIssue(
                    code="day_number",
                    path=["days", index, "day_number"],
                    area="internal",
                    message="Day numbers must be consecutive starting at one.",
                )
            )
        for position, activity in enumerate(day.activities):
            path: list[str | int] = ["days", index, "activities", position]
            error = activity_timing_error(activity, index, offset, last_arrival_day)
            if error is not None:
                code, message, _, _, _, _ = error
                issues.append(
                    ItineraryIssue(
                        code=code,
                        path=path,
                        message=message,
                        area="internal",
                        activity_id=activity.activity_id,
                    )
                )
                continue
            start, end, arrival, next_offset = _interval(activity, index, offset)
            if previous_start is not None and start < previous_start:
                issues.append(
                    ItineraryIssue(
                        code="activity_order",
                        path=path,
                        area="internal",
                        activity_id=activity.activity_id,
                        message="Activities must appear in chronological order.",
                    )
                )
            if previous_end is not None and start < previous_end:
                conflicts += 1
                issues.append(
                    ItineraryIssue(
                        code="activity_overlap",
                        path=path,
                        area="internal",
                        activity_id=activity.activity_id,
                        message="The timed activity overlaps an earlier activity.",
                    )
                )
            if activity.activity_type == "transportation" and arrival > index:
                transit_nights.update(range(index, arrival))
            previous_start = start
            previous_end = max(previous_end, end) if previous_end is not None else end
            offset = next_offset
    return ScheduleCheck(issues, transit_nights, conflicts)
