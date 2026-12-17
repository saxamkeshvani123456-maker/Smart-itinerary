import { accommodationOptions, emptyDraft, isRecord, validateDetails, validatePreferences, type Draft } from "@/components/planner/planner-model";
import type { HydratedTripSummary } from "@/lib/api/saved-cards";

const string = (value: unknown) => typeof value === "string" ? value : "";
const strings = (value: unknown): string[] => Array.isArray(value) ? value.filter((entry) => typeof entry === "string") : [];

export function draftFromSavedRequirements(value: unknown): Draft | null {
  if (!isRecord(value)) return null;
  const accommodation = value.accommodation;
  const trip = value.trip_type;
  const duration = value.trip_duration_days;
  const draft: Draft = {
    ...emptyDraft,
    starting_location: string(value.starting_location),
    destinations: strings(value.destinations),
    traveller_count: typeof value.traveller_count === "number" ? value.traveller_count : 0,
    start_date: string(value.start_date),
    end_date: string(value.end_date),
    trip_duration_days: typeof duration === "number" ? String(duration) : "",
    trip_type: trip === "round_trip" || trip === "one_way" ? trip : null,
    ending_location: string(value.ending_location),
    accommodation: typeof accommodation === "string" && Object.hasOwn(accommodationOptions, accommodation) ? accommodation as Draft["accommodation"] : null,
    avoid_preferences: strings(value.avoid_preferences),
    special_instructions: string(value.special_instructions),
  };
  return Object.keys(validateDetails(draft)).length || Object.keys(validatePreferences(draft)).length ? null : draft;
}

export function usableCover(cover: HydratedTripSummary["coverImage"]) {
  if (!cover) return null;
  const src = cover.thumbnailUrl || cover.imageUrl;
  if (cover.source === "manual")
    return /^\/api\/bff\/manual\/[\da-f-]{36}\/[\da-f-]{36}\/(file|thumbnail)$/i.test(src) ? src : null;
  try {
    const url = new URL(src);
    return (url.origin === "https://upload.wikimedia.org" || url.origin === "https://thumb.wikimedia.org") &&
      !url.username && !url.password ? url.href : null;
  } catch { return null; }
}
