// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { mockPlanClarificationRequired, mockPlanDraftPartialImages, mockPlanInfeasible, mockPlanPersistenceFailed } from "@/lib/fixtures/plan-outcomes";
import { mockValidationError422 } from "@/lib/fixtures/travel-validation";
import { canRetry, getPlanning, interpretPlanningResponse, launchPlanning, restorePlanning } from "@/components/generation/planning";
import { buildAutomaticPlanRequest } from "@/lib/api/guards";

const startedAt = 100;
const planInput = buildAutomaticPlanRequest({ starting_location: "Kyoto", destinations: ["Nara"], traveller_count: 1 });
function interpret(status: number, body: unknown) { return interpretPlanningResponse(status, body, null, startedAt); }

afterEach(() => {
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

describe("planning outcomes and logical submission", () => {
  it("keeps the complete response for saved and unsaved drafts regardless of photo availability", () => {
    expect(interpret(200, mockPlanDraftPartialImages)).toEqual({ kind: "saved", result: mockPlanDraftPartialImages });
    const unsaved = { ...mockPlanDraftPartialImages, itinerary_id: null, image_availability: "unavailable" };
    expect(interpret(200, unsaved)).toEqual({ kind: "unsaved", result: unsaved });
    expect(interpret(200, { ...unsaved, itinerary: { ...unsaved.itinerary, days: [] } }).kind).toBe("uncertain");
  });

  it("distinguishes blocked outcomes and a usable persistence failure", () => {
    expect(interpret(200, mockPlanClarificationRequired).kind).toBe("clarification");
    expect(interpret(200, mockPlanInfeasible).kind).toBe("infeasible");
    expect(interpret(503, mockPlanPersistenceFailed)).toEqual({ kind: "persistence", result: mockPlanPersistenceFailed });
    expect(interpret(503, {}).kind).toBe("failed");
    expect(interpret(200, mockPlanPersistenceFailed).kind).toBe("uncertain");
  });

  it("preserves structured issues and support references without displaying raw provider errors", () => {
    expect(interpret(422, mockValidationError422)).toMatchObject({
      kind: "failed",
      error: { status: 422, code: "validation_error", issues: { "destinations[1]": "Enter non-empty text." }, requestId: mockValidationError422.request_id },
    });
    for (const status of [403, 409, 413, 502, 503]) expect(interpret(status, {}).kind).toBe("failed");
    expect(interpret(504, {}).kind).toBe("uncertain");
    expect(interpret(200, { outcome: "draft" }).kind).toBe("uncertain");

    const validationFailed = interpret(502, {
      error: { code: "itinerary_validation_failed", message: "UNSAFE_RAW_ERROR_DETAIL" },
      request_id: "req-502-diag",
      generation: {
        prompt_version: "itinerary-v1.5.1",
        model: "gemini-3.5-flash-lite",
        duration_ms: 14200,
        provider_attempt_count: 2,
        correction_count: 1,
        token_usage_complete: true,
      },
      validation: {
        schema_valid: true,
        internal_consistency: "failed",
        request_constraints: "passed",
        external_verification: "unverified",
        issues: [
          {
            code: "activity_overlap",
            path: ["days", 0, "activities", 2],
            message: "UNSAFE_UPSTREAM_TEXT_DO_NOT_RENDER",
            area: "internal",
            severity: "error",
            auto_correctable: true,
          },
        ],
        metrics: { requested_destinations: 1, covered_destinations: 1 },
      },
    });
    expect(validationFailed).toMatchObject({
      kind: "failed",
      error: {
        status: 502,
        code: "itinerary_validation_failed",
        issues: {},
        requestId: "req-502-diag",
        diagnostics: {
          model: "gemini-3.5-flash-lite",
          durationMs: 14200,
          providerAttemptCount: 2,
          correctionCount: 1,
          validationAreas: ["internal"],
          validationIssues: [
            {
              code: "activity_overlap",
              area: "internal",
              path: "days[0].activities[2]",
              autoCorrectable: true,
            },
          ],
        },
      },
    });
    expect(JSON.stringify(validationFailed)).not.toContain("UNSAFE_");
  });

  it("preserves validated local windows and overlap minutes without provider text", () => {
    const departure = { day_number: 1, activity_number: 2, start_time: "22:00", end_time: "06:00", end_day_number: 2,
      start_utc_offset_minutes: 540, end_utc_offset_minutes: 300, duration_minutes: 720 };
    const arrival = { day_number: 2, activity_number: 1, start_time: "05:30", end_time: "07:00", end_day_number: 2,
      start_utc_offset_minutes: 300, end_utc_offset_minutes: 300, duration_minutes: 90 };
    const result = interpret(502, { error: { code: "itinerary_validation_failed" }, validation: { issues: [{
      code: "activity_overlap", area: "internal", path: ["days", 1, "activities", 0],
      message: "PRIVATE_PROVIDER_TEXT", schedule: { activity: arrival, conflicting_activity: departure, overlap_minutes: 30, extra: "PRIVATE_PROVIDER_TEXT" },
    }] } });
    expect(result).toMatchObject({ kind: "failed", error: { diagnostics: { validationIssues: [{
      code: "activity_overlap", schedule: { activity: arrival, conflicting_activity: departure, overlap_minutes: 30 },
    }] } } });
    expect(JSON.stringify(result)).not.toContain("PRIVATE_PROVIDER_TEXT");
    const malformed = interpret(502, { error: { code: "itinerary_validation_failed" }, validation: { issues: [{
      code: "activity_overlap", area: "internal", path: ["days", 1, "activities", 0],
      schedule: { activity: { ...arrival, start_time: "PRIVATE_PROVIDER_TEXT" }, overlap_minutes: 30 },
    }] } });
    expect(JSON.stringify(malformed)).not.toContain("PRIVATE_PROVIDER_TEXT");
    if (malformed.kind === "failed") expect(malformed.error.diagnostics?.validationIssues[0]?.schedule).toBeUndefined();
  });

  it("offers same-key retries only for eligible failures inside the documented window", () => {
    expect(canRetry(interpret(504, {}), startedAt + 1000)).toBe(true);
    expect(canRetry(interpret(504, {}), startedAt + 900000)).toBe(false);
    expect(canRetry(interpret(409, {}), startedAt + 10)).toBe(false);
  });

  it("records only identity and time before POST and ignores duplicate launches", async () => {
    const key = "3fa85f64-5717-4562-b3fc-2c963f66afa1";
    const fetchMock = vi.fn().mockImplementation(() => {
      const attempt = JSON.parse(sessionStorage.getItem("smart-itinerary.planning.v1") ?? "{}");
      expect(attempt).toEqual({ key, startedAt: expect.any(Number) });
      return new Promise<Response>((resolve) => queueMicrotask(() => resolve(new Response(JSON.stringify(mockPlanDraftPartialImages)))));
    });
    vi.stubGlobal("fetch", fetchMock);
    expect(launchPlanning(key, planInput)).toBe(true);
    expect(launchPlanning(key, planInput)).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({
      headers: { "idempotency-key": key, "x-requested-with": "SmartItinerary" },
      body: JSON.stringify(planInput),
    });
    await vi.waitFor(() => expect(getPlanning(key).kind).toBe("saved"));
  });

  it("restores an unresolved submission without any automatic network activity", () => {
    const key = "3fa85f64-5717-4562-b3fc-2c963f66afa2";
    sessionStorage.setItem("smart-itinerary.planning.v1", JSON.stringify({ key, startedAt: Date.now() }));
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    restorePlanning(key);
    expect(getPlanning(key).kind).toBe("uncertain");
    expect(launchPlanning(key, planInput)).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("restores sanitized 502 diagnostics from sessionStorage and omits missing counts", () => {
    const key = "3fa85f64-5717-4562-b3fc-2c963f66afa3";
    const partial = interpret(502, {
      error: { code: "itinerary_validation_failed" },
      request_id: "req-502-partial",
      validation: {
        issues: [
          { code: "route_anchor", path: ["trip_overview", "ending_location"], area: "request", severity: "error" },
        ],
      },
    });
    expect(partial.kind).toBe("failed");
    if (partial.kind !== "failed") return;
    expect(partial.error.diagnostics).toEqual({
      validationAreas: ["request"],
      validationIssues: [
        { code: "route_anchor", area: "request", path: "trip_overview.ending_location", autoCorrectable: true },
      ],
    });
    sessionStorage.setItem(
      "smart-itinerary.planning.v1",
      JSON.stringify({
        key,
        startedAt: Date.now(),
        failure: {
          kind: "failed",
          status: partial.error.status,
          code: partial.error.code,
          requestId: partial.error.requestId,
          diagnostics: partial.error.diagnostics,
        },
      }),
    );
    restorePlanning(key);
    const restored = getPlanning(key);
    expect(restored).toMatchObject({
      kind: "failed",
      error: {
        status: 502,
        code: "itinerary_validation_failed",
        issues: {},
        requestId: "req-502-partial",
        diagnostics: partial.error.diagnostics,
      },
    });
  });
});
