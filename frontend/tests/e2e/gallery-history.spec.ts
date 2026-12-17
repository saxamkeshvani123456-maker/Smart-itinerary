import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { extractHydratedTripCard } from "../../src/lib/api/saved-cards";
import { mockSavedPage, mockSavedTrip } from "../../src/lib/fixtures/saved-trips";
import { mockFoundAttractionImage, mockMissingAttractionImage } from "../../src/lib/fixtures/images";
import type { GalleryImage } from "../../src/lib/api/types";

const shots = "test-results/f19";
const saved = mockSavedTrip.itinerary_id;
const gallery = "9c6c1e24-2c1b-4c8d-9b30-2a4a81a30091";
const image = "9c6c1e24-2c1b-4c8d-9b30-2a4a81a30092";
const filename = "public/images/landing/fushimi-inari-torii.webp";
const photo = mockFoundAttractionImage.gallery![0]!;
const manual = (id: string): GalleryImage => ({
  source: "manual", image_url: `/api/bff/manual/${gallery}/${id}/file`, thumbnail_url: `/api/bff/manual/${gallery}/${id}/thumbnail`,
});

test.beforeEach(async ({ page }) => {
  await page.route("https://upload.wikimedia.org/**", (route) => route.fulfill({ path: filename, contentType: "image/webp" }));
  await page.route("**/api/bff/itineraries/{plan,generate,images}", (route) => route.abort());
});

async function openGallery(page: Page, missing = false, linked = false) {
  await page.route("**/api/bff/itineraries/saved/*", (route) => route.fulfill({ json: {
    ...mockSavedTrip, manual_gallery_ids: linked ? { "dest-1": gallery } : {},
    automatic_images: { "dest-1": { ...mockFoundAttractionImage, gallery: missing ? [] : [photo],
      ...(missing ? { status: "missing", image_url: null, thumbnail_url: null } : {}) }, "dest-2": mockMissingAttractionImage },
  } }));
  await page.goto(`/itineraries/${saved}?tab=photos`);
  await expect(page.getByRole("heading", { name: "Attractions & Photo Galleries" })).toBeVisible();
  return page.locator('[data-attraction-id="dest-1"]');
}

async function uploadDialog(page: Page, attraction: ReturnType<Page["locator"]>) {
  await attraction.getByRole("button", { name: "Add Your Own Photo" }).click();
  const dialog = page.getByRole("dialog", { name: "Add your own photo" });
  await expect(dialog).toBeVisible();
  return dialog;
}

test("retry is explicit, sends the full itinerary and updates all returned galleries", async ({ page }) => {
  const requests: unknown[] = [];
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/bff/itineraries/images?*", async (route) => {
    expect(new URL(route.request().url()).searchParams.get("itinerary_id")).toBe(saved);
    expect(route.request().headers()["x-requested-with"]).toBe("SmartItinerary");
    requests.push(route.request().postDataJSON());
    const updated = { ...mockFoundAttractionImage, gallery: [photo, mockFoundAttractionImage.gallery![1]!] };
    await route.fulfill({ json: { images: [updated, { ...mockMissingAttractionImage, status: "unavailable" }] } });
  });
  const card = await openGallery(page, true);
  await expect(card.getByText("No photographs available", { exact: true })).toBeVisible();
  await page.screenshot({ path: `${shots}/missing-photo-1440.png`, fullPage: true, animations: "disabled" });
  expect(requests).toHaveLength(0);
  await page.getByRole("button", { name: "Retry Photo Search" }).dblclick();
  await expect(card.getByText("2 photographs", { exact: true })).toBeVisible();
  await expect(page.locator('[data-attraction-id="dest-2"]').getByText("Photo lookup unavailable")).toBeVisible();
  expect(requests).toEqual([{ itinerary: mockSavedTrip.draft.itinerary, images_per_site: 8 }]);
  await page.screenshot({ path: `${shots}/attraction-photos-1440.png`, fullPage: true, animations: "disabled" });
  await card.getByRole("button", { name: "View Gallery" }).click();
  await expect(page.getByRole("dialog").getByText(/Photograph 1 of 2/)).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("dialog").getByText(/Photograph 2 of 2/)).toBeVisible();
  await page.screenshot({ path: `${shots}/multiple-photo-lightbox.png`, animations: "disabled" });
});

test("uploads only on confirmation, keeps a new gallery through failures and deletes one manual photograph", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  let create = 0, associations = 0, uploads = 0, deletes = 0;
  const card = await openGallery(page);
  await page.route("**/api/bff/manual/galleries", (route) => {
    create++;
    expect(route.request().postDataJSON()).toEqual({ itinerary: mockSavedTrip.draft.itinerary, destination_id: "dest-1" });
    return route.fulfill({ status: 201, json: { gallery_id: gallery } });
  });
  await page.route(`**/api/bff/itineraries/saved/${saved}/galleries`, (route) => {
    associations++;
    expect(route.request().postDataJSON()).toEqual({ gallery_id: gallery });
    return associations === 1 ? route.fulfill({ status: 503, json: { error: { code: "bff_upstream_unavailable" }, request_id: "link-reference" } }) :
      route.fulfill({ status: 204 });
  });
  await page.route(`**/api/bff/manual/${gallery}`, (route) => {
    uploads++;
    expect(route.request().headers()["x-gallery-key"]).toBeUndefined();
    expect(route.request().postDataBuffer()?.toString("latin1")).toContain('name="photograph"');
    return uploads === 1 ? route.fulfill({ status: 422, json: { error: { code: "invalid_photograph" } } }) :
      route.fulfill({ status: 201, json: { image_id: image } });
  });
  await page.route(`**/api/bff/manual/${gallery}/${image}/*`, (route) => route.fulfill({ path: filename, contentType: "image/webp" }));
  await page.route(`**/api/bff/manual/${gallery}/${image}`, (route) => {
    expect(route.request().method()).toBe("DELETE");
    deletes++;
    return route.fulfill({ status: 204 });
  });
  const dialog = await uploadDialog(page, card);
  await dialog.getByLabel("Choose photograph").setInputFiles({ name: "example.gif", mimeType: "image/gif", buffer: Buffer.from("GIF") });
  await expect(dialog.getByText("Choose a JPEG, PNG or WebP photograph.")).toBeVisible();
  await dialog.getByLabel("Choose photograph").setInputFiles({ name: "too-big.png", mimeType: "image/png", buffer: Buffer.alloc(5 * 1024 * 1024 + 1) });
  await expect(dialog.getByText("Choose a photograph no larger than 5 MiB.")).toBeVisible();
  await dialog.getByLabel("Choose photograph").setInputFiles(filename);
  await expect(dialog.getByRole("img", { name: "Selected photograph preview" })).toBeVisible();
  await page.screenshot({ path: `${shots}/manual-upload.png`, fullPage: true, animations: "disabled" });
  expect(create).toBe(0);
  await dialog.getByRole("button", { name: "Upload photograph" }).click();
  await expect(dialog.getByText("link-reference")).toBeVisible();
  await dialog.getByRole("button", { name: "Upload photograph" }).click();
  await expect(dialog.getByText(/rejected this request/)).toBeVisible();
  await dialog.getByRole("button", { name: "Upload photograph" }).click();
  await expect(dialog).not.toBeVisible();
  await expect(card.getByText("2 photographs", { exact: true })).toBeVisible();
  await expect(card.locator(`img[src="/api/bff/manual/${gallery}/${image}/thumbnail"]`)).toBeVisible();
  expect([create, associations, uploads]).toEqual([1, 2, 2]);
  await page.screenshot({ path: `${shots}/successful-upload.png`, fullPage: true, animations: "disabled" });
  await card.getByRole("button", { name: "Delete traveller photo 1" }).click();
  let confirmation = page.getByRole("alertdialog", { name: "Delete traveller photograph?" });
  await expect(confirmation).toBeVisible();
  await page.screenshot({ path: `${shots}/delete-photograph-confirmation.png`, animations: "disabled" });
  await confirmation.getByRole("button", { name: "Cancel" }).click();
  expect(deletes).toBe(0);
  await card.getByRole("button", { name: "Delete traveller photo 1" }).click();
  confirmation = page.getByRole("alertdialog", { name: "Delete traveller photograph?" });
  await confirmation.getByRole("button", { name: "Delete photograph" }).click();
  await expect(card.getByText("1 photograph", { exact: true })).toBeVisible();
  expect(deletes).toBe(1);
});

test("an existing gallery never triggers creation without its authorized session", async ({ page }) => {
  let creates = 0;
  const card = await openGallery(page, false, true);
  await page.route("**/api/bff/manual/galleries", (route) => { creates++; return route.abort(); });
  await page.route(`**/api/bff/manual/${gallery}`, (route) => route.fulfill({ status: 403, json: { error: { code: "gallery_key_unavailable" } } }));
  const dialog = await uploadDialog(page, card);
  await dialog.getByLabel("Choose photograph").setInputFiles(filename);
  await dialog.getByRole("button", { name: "Upload photograph" }).click();
  await expect(dialog.getByText(/original authorized browser session/)).toBeVisible();
  expect(creates).toBe(0);
});

test("an explicit combined search loads existing manual metadata and disables uploading at capacity", async ({ page }) => {
  await page.route("**/api/bff/itineraries/images?*", (route) => {
    expect(new URL(route.request().url()).searchParams.get("gallery_id")).toBe(gallery);
    return route.fulfill({ json: { images: [{ ...mockFoundAttractionImage, gallery: [photo],
      manual_gallery: Array.from({ length: 8 }, (_, i) => manual("9c6c1e24-2c1b-4c8d-9b30-2a4a81a3000" + i)) }, mockMissingAttractionImage] } });
  });
  await page.route(`**/api/bff/manual/${gallery}/**`, (route) => route.fulfill({ path: filename, contentType: "image/webp" }));
  const card = await openGallery(page, false, true);
  await card.getByRole("button", { name: "Load gallery & search photos" }).click();
  await expect(card.getByText("9 photographs", { exact: true })).toBeVisible();
  await expect(card.getByRole("button", { name: "Add Your Own Photo" })).toBeDisabled();
  await expect(card.getByText("Gallery limit reached.")).toBeVisible();
});

const cardOne = extractHydratedTripCard(mockSavedPage.items[0]!, mockSavedTrip);
const cardTwo = extractHydratedTripCard(mockSavedPage.items[1]!);

test("loads bounded hydrated pages, reuses original requirements and keeps the saved trip unchanged", async ({ page }) => {
  const offsets: string[] = [];
  await page.route("**/api/bff/itineraries/saved?*", (route) => {
    const params = new URL(route.request().url()).searchParams;
    expect(params.get("hydrate")).toBe("true");
    expect(params.get("limit")).toBe("9");
    offsets.push(params.get("offset")!);
    return route.fulfill({ json: params.get("offset") === "0" ? { items: [cardOne], next_offset: 9 } : { items: [cardTwo], next_offset: null } });
  });
  await page.route(`**/api/bff/itineraries/saved/${saved}`, (route) => route.fulfill({ json: mockSavedTrip }));
  await page.addInitScript(() => sessionStorage.setItem("smart-itinerary.planner.v1", JSON.stringify({ draft: {
    starting_location: "My existing draft", destinations: ["Nara"], traveller_count: 1, start_date: "", end_date: "",
    trip_duration_days: "", trip_type: null, ending_location: "", accommodation: null, avoid_preferences: [], special_instructions: "",
  }, submissionId: null })));
  await page.goto("/trips");
  await expect(page.getByRole("heading", { name: cardOne.trip_title })).toBeVisible();
  await page.getByRole("button", { name: "Load More Saved Trips" }).click();
  await expect(page.getByRole("heading", { name: cardTwo.trip_title })).toBeVisible();
  await expect(page.getByText("Trip details are temporarily unavailable.")).toBeVisible();
  expect(offsets).toEqual(["0", "9"]);
  await page.getByRole("button", { name: "Use as starting point" }).first().click();
  const confirm = page.getByRole("alertdialog", { name: "Replace your current planner draft?" });
  await confirm.getByRole("button", { name: "Use these requirements" }).click();
  await expect(page.getByLabel("Starting location (required)")).toHaveValue("Tokyo Station, Tokyo");
  await expect(page.getByLabel("End date")).toHaveValue("");
});

test("confirms only the selected trip deletion, then reloads history", async ({ page }) => {
  let deleted = false;
  let reads = 0;
  await page.route("**/api/bff/itineraries/saved?*", (route) => {
    reads++;
    return route.fulfill({ json: { items: deleted ? [cardTwo] : [cardOne, cardTwo], next_offset: null } });
  });
  await page.route(`**/api/bff/itineraries/saved/${saved}`, (route) => {
    expect(route.request().method()).toBe("DELETE");
    deleted = true;
    return route.fulfill({ status: 204 });
  });
  await page.goto("/trips");
  await page.getByRole("button", { name: "Delete " + cardOne.trip_title }).click();
  const dialog = page.getByRole("alertdialog", { name: "Delete saved itinerary?" });
  await expect(dialog).toContainText("Independently stored traveller photographs remain");
  await page.screenshot({ path: `${shots}/delete-trip-confirmation.png`, animations: "disabled" });
  await dialog.getByRole("button", { name: "Cancel" }).click();
  expect(deleted).toBe(false);
  await page.getByRole("button", { name: "Delete " + cardOne.trip_title }).click();
  await dialog.getByRole("button", { name: "Delete saved trip" }).click();
  await expect(page.getByRole("heading", { name: cardOne.trip_title })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: cardTwo.trip_title })).toBeVisible();
  await expect.poll(() => reads).toBe(2);
});

test("history unavailable, retry and empty are actual service states", async ({ page }) => {
  let requests = 0;
  await page.route("**/api/bff/itineraries/saved?*", (route) => {
    requests++;
    return requests === 1 ? route.fulfill({ status: 503, json: { error: { code: "history_unavailable" }, request_id: "history-ref" } }) :
      route.fulfill({ json: { items: [], next_offset: null } });
  });
  await page.goto("/trips");
  await expect(page.getByRole("heading", { name: /history is currently unavailable/ })).toBeVisible();
  await expect(page.getByText("history-ref", { exact: true })).toBeVisible();
  await page.screenshot({ path: `${shots}/history-unavailable.png`, fullPage: true, animations: "disabled" });
  await page.getByRole("button", { name: "Retry history" }).click();
  await expect(page.getByRole("heading", { name: "Every great adventure begins with an idea." })).toBeVisible();
  await page.screenshot({ path: `${shots}/history-empty.png`, fullPage: true, animations: "disabled" });
});

test("history hides previous cards when the session loses authorization", async ({ page }) => {
  await page.route("**/api/bff/itineraries/saved?*", (route) => {
    const offset = new URL(route.request().url()).searchParams.get("offset");
    return offset === "0" ? route.fulfill({ json: { items: [cardOne], next_offset: 9 } }) :
      route.fulfill({ status: 403, json: { error: { code: "access_denied" }, request_id: "history-denied-ref" } });
  });
  await page.goto("/trips");
  await expect(page.getByRole("heading", { name: cardOne.trip_title })).toBeVisible();
  await page.getByRole("button", { name: "Load More Saved Trips" }).click();
  await expect(page.getByRole("heading", { name: "Saved trip history is private" })).toBeVisible();
  await expect(page.getByRole("heading", { name: cardOne.trip_title })).toHaveCount(0);
});

for (const width of [360, 390, 768, 1280, 1440, 1920]) {
  test(`gallery and trip history fit ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    if (width === 390) await page.emulateMedia({ reducedMotion: "reduce" });
    await page.route("**/api/bff/itineraries/saved?*", (route) =>
      route.fulfill({ json: { items: [cardOne, cardTwo], next_offset: null } }));
    const card = await openGallery(page);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    if ([390, 1440].includes(width)) {
      if (width === 390) await page.screenshot({ path: `${shots}/attraction-photos-390-reduced.png`, fullPage: true, animations: "disabled" });
      await card.getByRole("button", { name: "View Gallery" }).click();
      await expect(page.getByRole("dialog").getByText(/Photograph 1 of 1/)).toBeVisible();
      if (width === 1440) await page.screenshot({ path: `${shots}/single-photo-lightbox.png`, animations: "disabled" });
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog")).not.toBeVisible();
      expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
    }
    await page.goto("/trips");
    await expect(page.getByRole("heading", { name: cardOne.trip_title })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    if ([390, 1440].includes(width)) {
      await page.screenshot({ path: `${shots}/my-trips-${width}.png`, fullPage: true, animations: "disabled" });
      expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
    }
  });
}

test("sample galleries remain read-only", async ({ page }) => {
  await page.goto("/itineraries/sample?tab=photos");
  await expect(page.getByRole("heading", { name: "Attractions & Photo Galleries" })).toBeVisible();
  await expect(page.getByRole("button", { name: "View Gallery" }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Add Your Own Photo" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Retry Photo Search" })).toHaveCount(0);
});
