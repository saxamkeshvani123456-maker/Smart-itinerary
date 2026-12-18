import { describe, expect, it } from "vitest";
import type { GalleryImage } from "@/lib/api/types";
import { mockPlanDraftPartialImages, mockPlanPersistenceFailed } from "@/lib/fixtures/plan-outcomes";
import { mockSavedTrip } from "@/lib/fixtures/saved-trips";
import { mockFoundAttractionImage } from "@/lib/fixtures/images";
import { sampleImages, sampleItinerary } from "@/lib/fixtures/sample-journal";
import { activityVisual, displayDate, journeySequence, timingNotes, toJournal } from "@/components/itinerary/journal-model";

describe("shared itinerary presentation model", () => {
  it("shows origin and return once while preserving genuine revisits", () => {
    expect(journeySequence("Jamnagar", ["Jamnagar", "Kyoto", "Tokyo", "Kyoto", "Jamnagar"], "Jamnagar", true).map(({ value }) => value)).toEqual(["Jamnagar", "Kyoto", "Tokyo", "Kyoto", "Jamnagar"]);
    expect(
      journeySequence(
        "Jamnagar, Gujarat, India",
        ["Jamnagar", "Jamnagar, Gujarat", "Kyoto, Japan", "Kyoto", "Jamnagar, Gujarat", "Jamnagar"],
        "Jamnagar, Gujarat, India",
        true,
      ).map(({ value }) => value),
    ).toEqual(["Jamnagar, Gujarat, India", "Kyoto, Japan", "Jamnagar, Gujarat, India"]);
  });
  it("uses saved data after retrieval and keeps only available result metadata", () => {
    const journal = toJournal({ kind: "saved", trip: mockSavedTrip });
    expect(journal.savedId).toBe(mockSavedTrip.itinerary_id);
    expect(journal.requestId).toBe(mockSavedTrip.draft.request_id);
    expect(journal.stages).toEqual([]);
    expect(journal.photoAvailability).toBeUndefined();
    expect(journal.manualGalleryIds).toBe(mockSavedTrip.manual_gallery_ids);
    expect(journal.attractions.map(({ photos }) => photos.length)).toEqual([8, 0]);
  });

  it("retains the stage and photo metadata for a current draft and identifies an unconfirmed save", () => {
    expect(toJournal({ kind: "current", response: mockPlanDraftPartialImages })).toMatchObject({
      savedId: null, savingUnconfirmed: false, photoAvailability: "partial", stages: mockPlanDraftPartialImages.stages,
    });
    expect(toJournal({ kind: "current", response: mockPlanPersistenceFailed })).toMatchObject({ savedId: null, savingUnconfirmed: true });
    const preview = toJournal({ kind: "preview", response: mockPlanDraftPartialImages });
    expect(preview.savedId).toBeNull();
    expect(preview.attractions.every(({ photos }) => photos.length === 0)).toBe(true);
    expect(preview.manualGalleryIds).toBeUndefined();
  });

  it("matches both destination IDs and does not associate meals or transport with photographs", () => {
    const journal = toJournal({ kind: "current", response: {
      ...mockPlanDraftPartialImages, automatic_images: { "dest-2": mockFoundAttractionImage },
    } });
    expect(journal.attractions.flatMap(({ photos }) => photos)).toEqual([]);
    const visit = journal.days[1]!.activities[0]!;
    expect(activityVisual(visit, journal)?.place.destination_id).toBe("dest-1");
    expect(activityVisual({ ...visit, activity_type: "meal" }, journal)).toBeNull();
    expect(activityVisual({ ...visit, activity_type: "transportation" }, journal)).toBeNull();
  });

  it("keeps actual counts, filters duplicates and limits manual photographs to protected paths", () => {
    const item = mockFoundAttractionImage.gallery![0]!;
    const thumbItem: GalleryImage = {
      ...item,
      thumbnail_url: "https://thumb.wikimedia.org/wikipedia/commons/thumb/0/01/Example.jpg/960px-Example.jpg",
    };
    const manual: GalleryImage = {
      ...item, source: "manual",
      image_url: "/api/bff/manual/9c6c1e24-2c1b-4c8d-9b30-2a4a81a30099/9c6c1e24-2c1b-4c8d-9b30-2a4a81a30092/file",
      thumbnail_url: null,
    };
    const journal = toJournal({ kind: "current", response: {
      ...mockPlanDraftPartialImages, automatic_images: { "dest-1": { ...mockFoundAttractionImage,
        gallery: [thumbItem, item, { ...item, image_url: "https://unrelated.example/private.jpg" }],
        manual_gallery: [manual, { ...manual, image_url: "https://upload.wikimedia.org/private.jpg" }],
      } },
    } });
    expect(journal.attractions[0]?.photos.map(({ source, src, thumbnailSrc }) => ({ source, src, thumbnailSrc }))).toEqual([
      { source: "automatic", src: thumbItem.image_url, thumbnailSrc: thumbItem.thumbnail_url },
      { source: "manual", src: manual.image_url, thumbnailSrc: manual.image_url },
    ]);
  });

  it("preserves date and overnight offset semantics without using browser local time", () => {
    const journal = toJournal({ kind: "sample", itinerary: sampleItinerary, images: sampleImages });
    expect(journal.overview?.start_date).toBeNull();
    expect(journal.attractions.map(({ photos }) => photos.length)).toEqual([1, 0, 1]);
    expect(journal.generation).toBeUndefined();
    expect(displayDate("2027-04-10")).toBe("10 Apr 2027");
    const night = mockPlanDraftPartialImages.itinerary.days[0]!.activities[0]!;
    expect(timingNotes(night)).toBe("+1d arrival · UTC+9");
    expect(timingNotes({ ...night, timing: { end_day_offset: 1, start_utc_offset_minutes: 330, end_utc_offset_minutes: 540 } })).toContain("UTC+5:30 → UTC+9");
  });
});
