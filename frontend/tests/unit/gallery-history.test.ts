import { describe, expect, it } from "vitest";
import { mergeGallery, protectedPhotoIds, validateUpload } from "@/components/galleries/gallery-workspace";
import { toJournal } from "@/components/itinerary/journal-model";
import { draftFromSavedRequirements, usableCover } from "@/components/trips/history-model";
import { MAX_MANUAL_UPLOAD_BYTES } from "@/lib/api/guards";
import { mockPlanDraftPartialImages } from "@/lib/fixtures/plan-outcomes";
import { mockFoundAttractionImage } from "@/lib/fixtures/images";
import { mockSavedTrip } from "@/lib/fixtures/saved-trips";
import { PrivateSavedTripCache, hydrateSavedPage } from "@/server/saved-hydration";
import { mockSavedPage } from "@/lib/fixtures/saved-trips";

const galleryId = "9c6c1e24-2c1b-4c8d-9b30-2a4a81a30099";
const imageId = "9c6c1e24-2c1b-4c8d-9b30-2a4a81a30092";

describe("photo management and trip history", () => {
  it("checks the file type and the exact 5 MiB boundary", () => {
    expect(validateUpload({ size: MAX_MANUAL_UPLOAD_BYTES, type: "image/webp" })).toBeNull();
    expect(validateUpload({ size: MAX_MANUAL_UPLOAD_BYTES + 1, type: "image/jpeg" })).toContain("5 MiB");
    expect(validateUpload({ size: 30, type: "image/gif" })).toContain("JPEG");
    expect(validateUpload({ size: 0, type: "image/png" })).toBeTruthy();
  });

  it("preserves existing photos across missing retry results and never pads or duplicates", () => {
    const base = toJournal({ kind: "current", response: mockPlanDraftPartialImages }).attractions[0]!;
    const failed = mergeGallery(base, { destination_id: "dest-1", source: "automatic", status: "unavailable" },
      { id: galleryId, linked: true, photos: [imageId], complete: true });
    expect(failed.photos.filter((photo) => photo.source === "automatic")).toHaveLength(8);
    expect(failed.photos.filter((photo) => photo.source === "manual")).toHaveLength(1);
    expect(protectedPhotoIds(failed.photos.at(-1)!)).toEqual({ gallery: galleryId, image: imageId });
    const one = mergeGallery({ ...base, photos: [] }, { ...mockFoundAttractionImage, gallery: [mockFoundAttractionImage.gallery![0]!, mockFoundAttractionImage.gallery![0]!] });
    expect(one.photos).toHaveLength(1);
    expect(protectedPhotoIds(one.photos[0]!)).toBeNull();
  });

  it("prefills from the actual original request without adding derived dates or photo settings", () => {
    const result = draftFromSavedRequirements({ ...mockSavedTrip.original_requirements, special_instructions: "Quiet mornings", avoid_preferences: ["Late trains"], images_per_site: 8 });
    expect(result).toMatchObject({
      destinations: ["Kyoto, Japan", "Fushimi Inari Taisha"], end_date: "", trip_duration_days: "2", special_instructions: "Quiet mornings",
      avoid_preferences: ["Late trains"], accommodation: "standard", trip_type: "one_way",
    });
    expect(result).not.toHaveProperty("images_per_site");
    expect(draftFromSavedRequirements({ traveller_count: 1 })).toBeNull();
  });

  it("limits covers to stored Wikimedia images and protected manual paths", () => {
    const cover = { imageUrl: "", imageTitle: null, attribution: null, licenseName: null, licenseUrl: null, sourcePage: null };
    expect(usableCover({ ...cover, source: "automatic", thumbnailUrl: "https://unrelated.example/private.jpg" })).toBeNull();
    expect(usableCover({ ...cover, source: "automatic", thumbnailUrl: "https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/Example.jpg/960px-Example.jpg" })).toContain("https://thumb.wikimedia.org/");
    expect(usableCover({ ...cover, source: "automatic", thumbnailUrl: "https://upload.wikimedia.org/wikipedia/commons/a/ab/Example.jpg" })).toContain("https://upload.wikimedia.org/");
    expect(usableCover({ ...cover, source: "manual", thumbnailUrl: `/api/bff/manual/${galleryId}/${imageId}/thumbnail` })).toContain("/thumbnail");
  });

  it("prevents invalidated in-flight detail requests from restoring stale cache entries", async () => {
    const cache = new PrivateSavedTripCache();
    let finish!: (value: typeof mockSavedTrip) => void;
    const deferred = new Promise<typeof mockSavedTrip>((resolve) => { finish = resolve; });
    const request = cache.getOrLoad("owner-a", mockSavedTrip.itinerary_id, () => deferred);
    cache.setCached("owner-b", mockSavedTrip.itinerary_id, mockSavedTrip);
    cache.invalidateOwner("owner-a");
    finish(mockSavedTrip);
    await request;
    expect(cache.getCached("owner-a", mockSavedTrip.itinerary_id)).toBeNull();
    expect(cache.getCached("owner-b", mockSavedTrip.itinerary_id)).toBe(mockSavedTrip);
  });

  it("bounds hydration and returns a fallback for a missing detail", async () => {
    let active = 0;
    let peak = 0;
    const result = await hydrateSavedPage({
      page: mockSavedPage, ownerHash: "mock-owner", concurrency: 1, cache: new PrivateSavedTripCache(),
      async fetchDetail(id) {
        peak = Math.max(peak, ++active);
        await Promise.resolve();
        active--;
        return id === mockSavedTrip.itinerary_id ? mockSavedTrip : null;
      },
    });
    expect(peak).toBe(1);
    expect(result.items.map(({ hydrationStatus }) => hydrationStatus)).toEqual(["hydrated", "fallback"]);
  });
});
