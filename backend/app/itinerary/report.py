from typing import Literal

from pydantic import BaseModel, Field

IssueArea = Literal["internal", "request", "uncertainty"]


class ScheduleWindow(BaseModel):
    day_number: int
    activity_number: int
    start_time: str
    end_time: str
    end_day_number: int
    start_utc_offset_minutes: int
    end_utc_offset_minutes: int
    duration_minutes: int


class ScheduleIssueDetails(BaseModel):
    activity: ScheduleWindow
    conflicting_activity: ScheduleWindow | None = None
    overlap_minutes: int | None = None
    elapsed_minutes: int | None = None


class ItineraryIssue(BaseModel):
    code: str
    path: list[str | int]
    message: str
    area: IssueArea
    severity: Literal["error", "warning"] = "error"
    auto_correctable: bool = True
    activity_id: str | None = None
    destination_id: str | None = None
    schedule: ScheduleIssueDetails | None = None


class ValidationMetrics(BaseModel):
    requested_destinations: int
    covered_destinations: int = 0
    recognized_mandatory_attractions: int = 0
    scheduled_mandatory_attractions: int = 0
    date_consistent: bool | None = None
    duration_consistent: bool | None = None
    schedule_conflicts: int | None = None


class QualityWarning(BaseModel):
    code: str
    day_number: int
    message: str


class ItineraryQuality(BaseModel):
    duration_days: int
    distinct_sightseeing_attractions: int
    scheduled_discoveries: int
    meal_opportunities: int
    rest_opportunities: int
    local_transport_days: int
    overnight_location_changes: int
    longest_identified_drive_minutes: int | None
    normalized_optional_sightseeing: int
    warnings: list[QualityWarning]


class ItineraryValidationReport(BaseModel):
    schema_valid: Literal[True] = True
    internal_consistency: Literal["passed", "failed", "not_applicable"]
    request_constraints: Literal["passed", "failed", "partially_checked", "not_applicable"]
    external_verification: Literal["unverified"] = "unverified"
    issues: list[ItineraryIssue] = Field(default_factory=list)
    metrics: ValidationMetrics
    provenance_repairs: int = 0
    image_hint_repairs: int = 0
    quality: ItineraryQuality | None = None

    @property
    def errors(self) -> list[ItineraryIssue]:
        return [issue for issue in self.issues if issue.severity == "error"]


DATA_LIMITATIONS = (
    "Place identities, route feasibility, travel times and UTC offsets are unverified estimates.",
    "Opening hours, transport and lodging availability, and access conditions are unverified.",
    "Natural-language requirements are only checked where deterministic rules apply.",
)
