import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  AUTOMATIC_IMAGES_PER_SITE,
  buildAutomaticImageRetrievalRequest,
  buildAutomaticPlanRequest,
  formatActivityTimingSummary,
  getActivityFallbackIcon,
  isDraftSaved,
  isGenerationDurationSupported,
  resolveActivityImages,
  resolveActivityVisual,
  toPhotoRecordsFromRetrieved,
  toTravelRequirementsInput,
} from "@/lib/api/guards";
import {
  mockFoundAttractionImage,
  mockImageRetrievalResponse,
  mockMissingAttractionImage,
  mockPartialAttractionImage,
  mockSingleAttractionImage,
} from "@/lib/fixtures/images";
import {
  mockDraftItinerary,
  mockPlanClarificationRequired,
  mockPlanDraftPartialImages,
  mockPlanInfeasible,
  mockPlanPersistenceFailed,
} from "@/lib/fixtures/plan-outcomes";
import { mockSavedPage, mockSavedTrip } from "@/lib/fixtures/saved-trips";
import {
  mockValidationError422,
  mockValidationSuccess,
} from "@/lib/fixtures/travel-validation";
import { MOTION_TOKENS } from "@/lib/motion/tokens";
import { getBffPlanTimeoutMs, isLoopbackOrigin } from "@/server/bff-spec";

describe("Stitch design tokens parity", () => {
  it("preserves all 26 color tokens in globals.css", () => {
    const tokensRaw = fs.readFileSync(
      path.resolve(__dirname, "../../../stitch-exports/design-system/tokens.json"),
      "utf8",
    );
    const tokens = JSON.parse(tokensRaw) as {
      colors: Array<{ id: string; value: string }>;
    };
    const css = fs.readFileSync(
      path.resolve(__dirname, "../../src/app/globals.css"),
      "utf8",
    );
    for (const color of tokens.colors) {
      expect(css).toContain(`--color-${color.id}: ${color.value};`);
    }
  });

  it("matches Stitch motion durations", () => {
    expect(MOTION_TOKENS.stateChange.durationMs).toBe(150);
    expect(MOTION_TOKENS.surfaceEnter.durationMs).toBe(320);
    expect(MOTION_TOKENS.cinematicReveal.durationMs).toBe(700);
    expect(MOTION_TOKENS.kenBurns.durationMs).toBe(18000);
  });
});

describe("API contract guards & fixtures", () => {
  it("enforces internal automatic images_per_site = 8 and strips it from validate/generate", () => {
    expect(AUTOMATIC_IMAGES_PER_SITE).toBe(8);
    const planReq = buildAutomaticPlanRequest({
      starting_location: "Jaipur, Rajasthan, India",
      destinations: ["Hawa Mahal, Jaipur, Rajasthan, India"],
      traveller_count: 2,
      trip_duration_days: 2,
    });
    expect(planReq.images_per_site).toBe(8);

    const imgReq = buildAutomaticImageRetrievalRequest({
      itinerary: mockDraftItinerary,
    });
    expect(imgReq.images_per_site).toBe(8);

    const stripped = toTravelRequirementsInput(planReq);
    expect("images_per_site" in stripped).toBe(false);
    expect(stripped.starting_location).toBe("Jaipur, Rajasthan, India");
  });

  it("supports variable 0-8 photo counts without padding and maps non-sightseeing activities to icons", () => {
    expect(toPhotoRecordsFromRetrieved(mockFoundAttractionImage, "Fushimi").length).toBe(8);
    expect(toPhotoRecordsFromRetrieved(mockPartialAttractionImage, "Kinkaku-ji").length).toBe(3);
    expect(toPhotoRecordsFromRetrieved(mockSingleAttractionImage, "Amer Fort").length).toBe(1);
    expect(toPhotoRecordsFromRetrieved(mockMissingAttractionImage, "Uji").length).toBe(0);
    expect(getActivityFallbackIcon("meal")).toBe("restaurant");
    expect(getActivityFallbackIcon("transportation")).toBe("directions_transit");
    expect(getActivityFallbackIcon("rest")).toBe("hotel");

    const day1Transit = mockDraftItinerary.days[0]!.activities[0]!;
    const transitVisual = resolveActivityVisual(
      day1Transit,
      mockDraftItinerary,
      mockPlanDraftPartialImages.automatic_images,
    );
    expect(transitVisual.kind).toBe("icon");
    if (transitVisual.kind === "icon") {
      expect(transitVisual.iconName).toBe("directions_transit");
    }

    const day2Shrine = mockDraftItinerary.days[1]!.activities[0]!;
    const shrineVisual = resolveActivityVisual(
      day2Shrine,
      mockDraftItinerary,
      mockPlanDraftPartialImages.automatic_images,
    );
    expect(shrineVisual.kind).toBe("attraction");
    if (shrineVisual.kind === "attraction") {
      expect(shrineVisual.photos.length).toBe(8);
    }
  });

  it("enforces the 14-day generation limit", () => {
    expect(isGenerationDurationSupported(undefined)).toBe(true);
    expect(isGenerationDurationSupported(null)).toBe(true);
    expect(isGenerationDurationSupported(14)).toBe(true);
    expect(isGenerationDurationSupported(15)).toBe(false);
    expect(isGenerationDurationSupported(0)).toBe(false);
  });

  it("models all backend outcomes and unsaved drafts cleanly", () => {
    expect(isDraftSaved(mockPlanDraftPartialImages)).toBe(true);
    expect(isDraftSaved(mockPlanPersistenceFailed)).toBe(false);
    expect(mockPlanClarificationRequired.itinerary.planning_status).toBe(
      "clarification_required",
    );
    expect(mockPlanInfeasible.itinerary.planning_status).toBe("infeasible");
    expect(mockPlanPersistenceFailed.warnings?.[0]?.code).toBe("itinerary_save_failed");
  });

  it("joins attraction photos only for attraction destinations", () => {
    const day1Transit = mockDraftItinerary.days[0]!.activities[0]!;
    const day2Shrine = mockDraftItinerary.days[1]!.activities[0]!;
    expect(
      resolveActivityImages(
        day1Transit,
        mockDraftItinerary,
        mockPlanDraftPartialImages.automatic_images,
      ),
    ).toBeNull();
    expect(
      resolveActivityImages(
        day2Shrine,
        mockDraftItinerary,
        mockPlanDraftPartialImages.automatic_images,
      )?.status,
    ).toBe("found");
    expect(formatActivityTimingSummary(day1Transit.timing)).toBe("+1d arrival");
  });

  it("validates fixture shapes for validation, images, and saved trips", () => {
    expect(mockValidationSuccess.derived_values.end_date).toBe("2027-04-12");
    expect(mockValidationError422.issues).toHaveLength(2);
    expect(mockImageRetrievalResponse.images).toHaveLength(5);
    expect(mockSavedPage.items).toHaveLength(2);
    expect(mockSavedTrip.manual_gallery_ids["dest-2"]).toBeDefined();
  });
});

describe("BFF security specification helpers", () => {
  it("defaults planning timeout to 300 seconds and validates loopback origins", () => {
    expect(getBffPlanTimeoutMs({})).toBe(300_000);
    expect(getBffPlanTimeoutMs({ BFF_PLAN_TIMEOUT_MS: "250000" })).toBe(250_000);
    expect(isLoopbackOrigin("http://127.0.0.1:3000")).toBe(true);
    expect(isLoopbackOrigin("localhost:3000")).toBe(true);
    expect(isLoopbackOrigin("https://evil.example")).toBe(false);
  });
});
