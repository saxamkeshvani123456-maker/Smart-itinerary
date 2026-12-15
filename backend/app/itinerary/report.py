from typing import Literal

from pydantic import BaseModel, Field

IssueArea = Literal["internal", "request", "uncertainty"]


class ItineraryIssue(BaseModel):
    code: str
    path: list[str | int]
    message: str
    area: IssueArea
    severity: Literal["error", "warning"] = "error"
    auto_correctable: bool = True
    activity_id: str | None = None
    destination_id: str | None = None


class ValidationMetrics(BaseModel):
    requested_destinations: int
    covered_destinations: int = 0
    recognized_mandatory_attractions: int = 0
    scheduled_mandatory_attractions: int = 0
    date_consistent: bool | None = None
    duration_consistent: bool | None = None
    schedule_conflicts: int | None = None


class ItineraryValidationReport(BaseModel):
    schema_valid: Literal[True] = True
    internal_consistency: Literal["passed", "failed", "not_applicable"]
    request_constraints: Literal["passed", "failed", "partially_checked", "not_applicable"]
    external_verification: Literal["unverified"] = "unverified"
    issues: list[ItineraryIssue] = Field(default_factory=list)
    metrics: ValidationMetrics
    provenance_repairs: int = 0

    @property
    def errors(self) -> list[ItineraryIssue]:
        return [issue for issue in self.issues if issue.severity == "error"]


DATA_LIMITATIONS = (
    "Place identities, route feasibility, travel times and UTC offsets are unverified estimates.",
    "Opening hours, transport and lodging availability, and access conditions are unverified.",
    "Natural-language requirements are only checked where deterministic rules apply.",
)
