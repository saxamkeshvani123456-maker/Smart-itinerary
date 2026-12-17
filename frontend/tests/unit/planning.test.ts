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
});
