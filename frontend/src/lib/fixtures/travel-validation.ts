import type {
  TravelValidationResult,
  ValidationErrorResponse,
} from "../api/types";

export const mockValidationSuccess: TravelValidationResult = {
  normalized_requirements: {
    starting_location: "Kyoto, Japan",
    destinations: ["Fushimi Inari Taisha", "Nara, Japan"],
    traveller_count: 2,
    start_date: "2027-04-10",
    end_date: "2027-04-12",
    trip_duration_days: 3,
    trip_type: "round_trip",
    ending_location: "Kyoto, Japan",
    accommodation: "auto",
    avoid_preferences: [],
    special_instructions: null,
  },
  applied_defaults: {
    trip_type: "round_trip",
    ending_location: "Kyoto, Japan",
    accommodation: "auto",
    avoid_preferences: [],
    special_instructions: null,
  },
  derived_values: {
    end_date: "2027-04-12",
  },
  warnings: [
    {
      field: "destinations",
      code: "duplicates_removed",
      message: "Removed duplicate destination entries while preserving your order.",
    },
  ],
};

export const mockValidationError422: ValidationErrorResponse = {
  error: {
    code: "validation_error",
    message: "The request contains invalid or missing data.",
  },
  request_id: "6c99a1bcaf704516955cb7d3ef6a5969",
  issues: [
    {
      field: ["traveller_count"],
      code: "greater_than_equal",
      message: "Enter a value of at least 1.",
    },
    {
      field: ["destinations", 1],
      code: "string_too_short",
      message: "Enter non-empty text.",
    },
  ],
};
