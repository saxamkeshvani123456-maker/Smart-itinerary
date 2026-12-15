from typing import Literal

from pydantic import BaseModel


class OutputIssue(BaseModel):
    path: list[str | int]
    error_type: str
    message: str


class OutputDiagnostics(BaseModel):
    category: Literal["json_syntax", "schema_validation", "candidate_finish", "provider_response"]
    issues: tuple[OutputIssue, ...] = ()
    issue_count: int = 0
    line: int | None = None
    column: int | None = None

    @property
    def can_correct(self) -> bool:
        return (
            self.category == "schema_validation"
            and bool(self.issues)
            and self.issue_count == len(self.issues)
            and all(issue.error_type in CORRECTABLE_ERRORS for issue in self.issues)
        )


CORRECTABLE_ERRORS = {
    "missing": "Include the required field, even when its permitted value is null or empty.",
    "literal_error": "Use an exact value from the schema enumeration.",
    "enum": "Use an exact value from the schema enumeration.",
    "string_type": "Provide a JSON string.",
    "bool_type": "Provide a JSON boolean.",
    "int_type": "Provide a JSON integer.",
    "list_type": "Provide a JSON array.",
    "dict_type": "Provide a JSON object.",
    "model_type": "Provide a JSON object with its required fields.",
    "date_parsing": "Use a valid ISO calendar date.",
    "date_type": "Use a valid ISO calendar date.",
    "greater_than_equal": "Meet the schema's minimum value.",
    "less_than_equal": "Meet the schema's maximum value.",
    "itinerary_local_time": "Use local HH:MM time.",
    "itinerary_destination_source": "Make source, reference, original label and mandatory agree.",
    "itinerary_status_shape": "Match the overview, days, questions and reasons to the status.",
    "itinerary_day_sequence": "Number the days consecutively from one.",
    "itinerary_destination_id": "Use unique, non-empty destination identifiers.",
    "itinerary_destination_reference": "Reference an existing destination of the appropriate type.",
}
