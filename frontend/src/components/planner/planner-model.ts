import { buildAutomaticPlanRequest, MAX_AVOID_PREFERENCES, MAX_DESTINATIONS, MAX_GENERATION_DAYS, toTravelRequirementsInput } from "@/lib/api/guards";
import type { Accommodation, TravelRequirementsInput, TravelValidationResult, TripType } from "@/lib/api/types";

export const accommodationOptions = {
  auto: ["Decide automatically", "Choose a style that fits the journey."],
  standard: ["Standard", "Comfortable, familiar stays."],
  affordable: ["Affordable", "Simple, practical stays."],
  luxury: ["Luxury", "Refined stays with extra comforts."],
  hostel: ["Hostel", "Social, informal accommodation."],
  resort: ["Resort", "Relaxed stays with on-site facilities."],
} as const satisfies Record<Accommodation, readonly [string, string]>;

export interface Draft {
  starting_location: string;
  destinations: string[];
  traveller_count: number;
  start_date: string;
  end_date: string;
  trip_duration_days: string;
  trip_type: TripType | null;
  ending_location: string;
  accommodation: Accommodation | null;
  avoid_preferences: string[];
  special_instructions: string;
}

export const emptyDraft: Draft = {
  starting_location: "", destinations: [], traveller_count: 1, start_date: "", end_date: "",
  trip_duration_days: "", trip_type: null, ending_location: "", accommodation: null,
  avoid_preferences: [], special_instructions: "",
};

export type Issues = Record<string, string>;
export const isRecord = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value);
const strings = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");
const validAccommodation = (value: unknown): value is Accommodation =>
  typeof value === "string" && Object.hasOwn(accommodationOptions, value);

export function recoverDraft(value: unknown): Draft {
  if (!isRecord(value)) return emptyDraft;
  const { starting_location, destinations, traveller_count, start_date, end_date, trip_duration_days,
    trip_type, ending_location, accommodation, avoid_preferences, special_instructions } = value;
  if (
    typeof starting_location !== "string" || !strings(destinations) || typeof traveller_count !== "number" ||
    typeof start_date !== "string" || typeof end_date !== "string" || typeof trip_duration_days !== "string" ||
    !(trip_type === null || trip_type === "round_trip" || trip_type === "one_way") ||
    typeof ending_location !== "string" || !(accommodation === null || validAccommodation(accommodation)) ||
    !strings(avoid_preferences) || typeof special_instructions !== "string"
  ) return emptyDraft;
  return { starting_location, destinations, traveller_count, start_date, end_date, trip_duration_days,
    trip_type, ending_location, accommodation, avoid_preferences, special_instructions };
}

function calendarDay(date: string): number {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date.startsWith("0000")) return NaN;
  const time = Date.parse(date + "T00:00:00Z");
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === date ? time / 86400000 : NaN;
}

export const inclusiveDays = (start: string, end: string) => calendarDay(end) - calendarDay(start) + 1;

export function validateDetails(draft: Draft): Issues {
  const issues: Issues = {};
  const location = draft.starting_location.trim();
  if (!location || location.length > 200) issues.starting_location = "Enter a starting location of 1 to 200 characters.";
  if (!draft.destinations.length || draft.destinations.length > MAX_DESTINATIONS) issues.destinations = "Enter 1 to 50 destinations.";
  draft.destinations.forEach((name, index) => {
    if (!name.trim() || name.trim().length > 200) issues[`destinations[${index}]`] = "Enter 1 to 200 characters.";
  });
  if (!Number.isInteger(draft.traveller_count) || draft.traveller_count < 1 || draft.traveller_count > 100)
    issues.traveller_count = "Enter a whole number from 1 to 100.";
  if (draft.ending_location.trim().length > 200) issues.ending_location = "Use at most 200 characters.";
  for (const field of ["start_date", "end_date"] as const) {
    if (draft[field] && !Number.isFinite(calendarDay(draft[field]))) issues[field] = "Enter a valid calendar date.";
  }
  const duration = Number(draft.trip_duration_days);
  if (draft.trip_duration_days && (!/^\d+$/.test(draft.trip_duration_days) || duration < 1 || duration > MAX_GENERATION_DAYS))
    issues.trip_duration_days = "Enter a whole number from 1 to 14.";
  if (draft.start_date && draft.end_date) {
    const days = inclusiveDays(draft.start_date, draft.end_date);
    if (days < 1) issues.end_date = "End date must be on or after the start date.";
    else if (days > MAX_GENERATION_DAYS) issues.end_date = "The date range must span at most 14 calendar days.";
    else if (draft.trip_duration_days && duration !== days && !issues.trip_duration_days)
      issues.trip_duration_days = `Enter ${days} days to match the dates, or leave duration blank.`;
  }
  return issues;
}

export function validatePreferences(draft: Draft): Issues {
  const issues: Issues = {};
  if (draft.accommodation !== null && !validAccommodation(draft.accommodation)) issues.accommodation = "Choose an accommodation style.";
  if (draft.avoid_preferences.length > MAX_AVOID_PREFERENCES) issues.avoid_preferences = "Enter at most 30 preferences.";
  draft.avoid_preferences.forEach((value, index) => {
    if (!value.trim() || value.trim().length > 200) issues[`avoid_preferences[${index}]`] = "Enter 1 to 200 characters.";
  });
  if (draft.special_instructions.length > 4000) issues.special_instructions = "Use at most 4,000 characters.";
  return issues;
}

export function toRequest(draft: Draft): TravelRequirementsInput {
  const { start_date, end_date, trip_duration_days, trip_type, accommodation } = draft;
  const ending_location = draft.ending_location.trim();
  const special_instructions = draft.special_instructions.trim();
  return toTravelRequirementsInput({
    starting_location: draft.starting_location.trim(),
    destinations: draft.destinations.map((name) => name.trim()),
    traveller_count: draft.traveller_count,
    ...(start_date && { start_date }),
    ...(end_date && { end_date }),
    ...(trip_duration_days && { trip_duration_days: Number(trip_duration_days) }),
    ...(trip_type && { trip_type }),
    ...(ending_location && { ending_location }),
    ...(accommodation && { accommodation }),
    ...(draft.avoid_preferences.length > 0 && { avoid_preferences: draft.avoid_preferences.map((value) => value.trim()) }),
    ...(special_instructions && { special_instructions }),
  });
}

export function parseEntries(value: string) {
  return value.split(/\r?\n/).map((part) => part.trim()).filter(Boolean);
}

export function isValidationResult(value: unknown): value is TravelValidationResult {
  if (!isRecord(value)) return false;
  const { normalized_requirements: n, applied_defaults, derived_values, warnings } = value;
  return isRecord(n) && typeof n.starting_location === "string" && strings(n.destinations) &&
    Number.isInteger(n.traveller_count) && (n.trip_type === "round_trip" || n.trip_type === "one_way") &&
    validAccommodation(n.accommodation) && strings(n.avoid_preferences) &&
    [n.start_date, n.end_date, n.ending_location, n.special_instructions].every((v) => v === null || typeof v === "string") &&
    (n.trip_duration_days === null || Number.isInteger(n.trip_duration_days)) &&
    isRecord(applied_defaults) && isRecord(derived_values) && Array.isArray(warnings) &&
    warnings.every((w) => isRecord(w) && typeof w.message === "string" && typeof w.code === "string" && typeof w.field === "string");
}

export function readIssues(value: unknown): Issues {
  const issues: Issues = {};
  if (!isRecord(value) || !Array.isArray(value.issues)) return issues;
  for (const issue of value.issues) {
    if (!isRecord(issue) || typeof issue.message !== "string" || !Array.isArray(issue.field)) continue;
    const [field, index] = issue.field;
    const key = typeof field === "string" && Object.hasOwn(emptyDraft, field)
      ? (Number.isInteger(index) && (field === "destinations" || field === "avoid_preferences") ? `${field}[${index}]` : field)
      : "body";
    issues[key] = issues[key] ? `${issues[key]} ${issue.message}` : issue.message;
  }
  return issues;
}

export function generationHandoff(original: TravelRequirementsInput, validated: TravelValidationResult, idempotencyKey: string) {
  return { original, validated, idempotencyKey, request: buildAutomaticPlanRequest(original) };
}
export type GenerationHandoff = ReturnType<typeof generationHandoff>;
