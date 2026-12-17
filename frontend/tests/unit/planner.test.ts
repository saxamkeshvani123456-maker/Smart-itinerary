import { describe, expect, it } from "vitest";
import { emptyDraft, generationHandoff, inclusiveDays, isValidationResult, parseEntries, readIssues, recoverDraft, toRequest, validateDetails, validatePreferences } from "@/components/planner/planner-model";
import { mockValidationError422, mockValidationSuccess } from "@/lib/fixtures/travel-validation";

const minimal = { ...emptyDraft, starting_location: " Kyoto Station, Japan ", destinations: ["Nara, Japan"] };

describe("planner contract", () => {
  it("requires the three core inputs and preserves geographic qualifiers", () => {
    expect(validateDetails({ ...emptyDraft, starting_location: " ", traveller_count: 0 })).toEqual({
      starting_location: expect.any(String), destinations: expect.any(String), traveller_count: expect.any(String),
    });
    expect(validateDetails(minimal)).toEqual({});
    expect(toRequest(minimal)).toEqual({ starting_location: "Kyoto Station, Japan", destinations: ["Nara, Japan"], traveller_count: 1 });
    expect(parseEntries("Kyoto, Japan\r\n\n Nara, Japan ")).toEqual(["Kyoto, Japan", "Nara, Japan"]);
  });

  it("rejects invalid counts, lengths and preference choices", () => {
    expect(validateDetails({ ...minimal, traveller_count: 100, destinations: Array(50).fill("Nara") })).toEqual({});
    for (const count of [0, 101, 1.5]) expect(validateDetails({ ...minimal, traveller_count: count }).traveller_count).toBeTruthy();
    expect(validateDetails({ ...minimal, destinations: Array(51).fill("Nara") }).destinations).toBeTruthy();
    expect(validateDetails({ ...minimal, destinations: ["x".repeat(201)] })["destinations[0]"]).toBeTruthy();
    expect(validatePreferences({ ...minimal, avoid_preferences: Array(31).fill("stairs"), special_instructions: "x".repeat(4001) }))
      .toEqual({ avoid_preferences: expect.any(String), special_instructions: expect.any(String) });
  });

  it("counts inclusive dates across calendar and clock changes", () => {
    expect(inclusiveDays("2024-02-28", "2024-03-01")).toBe(3);
    expect(inclusiveDays("2026-10-31", "2026-11-02")).toBe(3);
    expect(inclusiveDays("2026-02-30", "2026-03-01")).toBeNaN();
    expect(validateDetails({ ...minimal, start_date: "2026-01-01", end_date: "2026-01-14" })).toEqual({});
    expect(validateDetails({ ...minimal, start_date: "2026-01-01", end_date: "2026-01-15" }).end_date).toBeTruthy();
    expect(validateDetails({ ...minimal, start_date: "2026-01-03", end_date: "2026-01-01" }).end_date).toBeTruthy();
    expect(validateDetails({ ...minimal, start_date: "2026-01-01", end_date: "2026-01-03", trip_duration_days: "2" }).trip_duration_days).toBeTruthy();
    expect(toRequest({ ...minimal, start_date: "2026-01-01", trip_duration_days: "2" })).not.toHaveProperty("end_date");
  });

  it("preserves explicit defaults and permits a one-way trip without an endpoint", () => {
    expect(toRequest({ ...minimal, trip_type: "one_way" })).toMatchObject({ trip_type: "one_way" });
    expect(toRequest({ ...minimal, trip_type: "one_way" })).not.toHaveProperty("ending_location");
    expect(toRequest({ ...minimal, trip_type: "round_trip", accommodation: "auto", avoid_preferences: ["No stairs"], special_instructions: "Quiet mornings" }))
      .toMatchObject({ accommodation: "auto", trip_type: "round_trip", avoid_preferences: ["No stairs"], special_instructions: "Quiet mornings" });
    expect(toRequest(minimal)).not.toHaveProperty("accommodation");
  });

  it("maps indexed validation issues and checks successful response shape", () => {
    expect(readIssues(mockValidationError422)).toHaveProperty(["destinations[1]"]);
    expect(isValidationResult(mockValidationSuccess)).toBe(true);
    expect(isValidationResult({ ...mockValidationSuccess, normalized_requirements: {} })).toBe(false);
    expect(recoverDraft({ ...minimal, extra: "discarded" })).toEqual(minimal);
    expect(recoverDraft({ ...minimal, accommodation: "unsupported" })).toEqual(emptyDraft);
  });

  it("carries the original and normalized requests with the existing automatic photo policy", () => {
    const original = toRequest(minimal);
    expect(original).not.toHaveProperty("images_per_site");
    const handoff = generationHandoff(original, mockValidationSuccess, "submission-one");
    expect(handoff).toEqual({
      original, validated: mockValidationSuccess, idempotencyKey: "submission-one",
      request: { ...original, images_per_site: 8 },
    });
  });
});
