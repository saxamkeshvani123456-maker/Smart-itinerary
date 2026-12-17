import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mockPlanDraftPartialImages, mockPlanPersistenceFailed } from "../../src/lib/fixtures/plan-outcomes";
import { mockSavedTrip } from "../../src/lib/fixtures/saved-trips";
import { mockFoundAttractionImage, mockMissingAttractionImage } from "../../src/lib/fixtures/images";
import type { PlanResponse } from "../../src/lib/api/types";

const folder = "test-results/f18";
const savedRoute = "/itineraries/" + mockSavedTrip.itinerary_id;
const first = mockFoundAttractionImage.gallery![0]!;
const second = mockFoundAttractionImage.gallery![1]!;
const twoImages = { "dest-1": { ...mockFoundAttractionImage, gallery: [first, second] }, "dest-2": mockMissingAttractionImage };

test.beforeEach(async ({ page }) => {
  await page.route("https://upload.wikimedia.org/**", (route) =>
    route.fulfill({ path: "public/images/landing/fushimi-inari-torii.webp", contentType: "image/webp" }));
});

async function selectTab(page: Page, label: string) {
  await page.getByRole("tab", { name: label, exact: true }).click();
  await expect(page.getByRole("tab", { name: label, exact: true })).toHaveAttribute("aria-selected", "true");
}

test("saved journal reads through the BFF and renders the four actual sections", async ({ page }) => {
  const calls: string[] = [];
  await page.route("**/api/bff/itineraries/saved/*", (route) => {
    calls.push(route.request().url());
    return route.fulfill({ json: { ...mockSavedTrip, automatic_images: twoImages } });
  });
  const providers: string[] = [];
  await page.route("**/api/bff/itineraries/{plan,generate,images}", (route) => {
    providers.push(route.request().url()); return route.abort();
  });
  await page.goto(savedRoute);
  await expect(page.getByRole("heading", { name: mockSavedTrip.trip_title })).toBeVisible();
  await expect(page.getByText("Saved to My Trips")).toBeVisible();
  await expect(page.getByText("2 travellers", { exact: true })).toBeVisible();
  await expect(page.getByRole("list", { name: "Places in visiting order" })).toContainText("Kyoto");
  await page.getByText("Planning transparency", { exact: true }).click();
  await expect(page.getByText("External verification", { exact: true })).toBeVisible();
  await expect(page.getByText("Opening hours, transport and lodging availability, and access conditions are unverified.")).toBeVisible();
  await selectTab(page, "Day by Day");
  await expect(page.getByText("+1d arrival", { exact: false })).toBeVisible();
  await expect(page.getByText("465 min")).toBeVisible();
  await expect(page.locator('[data-activity-type="transportation"]')).toBeVisible();
  await expect(page.getByRole("list", { name: "Scheduled activities" }).getByRole("img")).toHaveCount(0);
  await page.getByRole("button", { name: /Day 02/ }).click();
  await expect(page.getByRole("heading", { name: "Shrine gates and quiet temple gardens" })).toBeVisible();
  await expect(page.getByText("2 photographs", { exact: true })).toBeVisible();
  await expect(page.getByText("No photographs available", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Shrine gates and quiet temple gardens" })).toBeVisible();
  await selectTab(page, "Attractions & Photos");
  await page.getByRole("button", { name: /View Fushimi Inari Taisha/ }).first().click();
  const lightbox = page.getByRole("dialog");
  await expect(lightbox).toBeVisible();
  await expect(lightbox.getByText(/Photograph 1 of 2/)).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(lightbox.getByText(/Photograph 2 of 2/)).toBeVisible();
  await expect(lightbox.getByRole("link", { name: "Source page" })).toBeVisible();
  await expect(lightbox.getByRole("link", { name: "CC BY-SA 4.0" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(lightbox).not.toBeVisible();
  await selectTab(page, "Travel & Stay");
  await expect(page.getByText("Overnight coach or daytime Shinkansen.")).toBeVisible();
  await expect(page.getByText(/Suggested area: Higashiyama/)).toBeVisible();
  expect(calls.length).toBeGreaterThan(0);
  expect(providers).toEqual([]);
});

test("hero tries another returned photograph when the first file is broken", async ({ page }) => {
  await page.route(first.image_url!, (route) => route.abort());
  await page.route("**/api/bff/itineraries/saved/*", (route) => route.fulfill({ json: { ...mockSavedTrip, automatic_images: twoImages } }));
  await page.goto(savedRoute);
  await expect(page.locator(".journal-hero img")).toHaveAttribute("src", second.image_url!);
  await expect(page.getByTestId("hero-photo-caption")).toContainText("Fushimi Inari Taisha");
});

async function current(page: Page, response: PlanResponse) {
  await page.addInitScript((plan) => sessionStorage.setItem("smart-itinerary.current-plan.v1", JSON.stringify(plan)), response);
  await page.goto("/itineraries/current");
}

test("persistence-failed current itinerary has a neutral banner and full journal", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await current(page, mockPlanPersistenceFailed);
  await expect(page.getByText("Saving could not be confirmed", { exact: true })).toBeVisible();
  await expect(page.getByTestId("neutral-hero")).toBeVisible();
  await expect(page.getByText("Saved to My Trips")).toHaveCount(0);
  await page.screenshot({ path: `${folder}/unsaved-no-photo-1280.png`, fullPage: true, animations: "disabled" });
  await selectTab(page, "Day by Day");
  await expect(page.getByText("+1d arrival", { exact: false })).toBeVisible();
});

test("missing current itinerary offers recovery without planning again", async ({ page }) => {
  const calls: string[] = [];
  await page.route("**/api/bff/itineraries/{plan,generate,images}", (route) => {
    calls.push(route.request().url());
    return route.abort();
  });
  await page.goto("/itineraries/current");
  await expect(page.getByRole("heading", { name: "No current itinerary in this tab" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Check My Trips" })).toBeVisible();
  expect(calls).toEqual([]);
});

for (const status of [403, 404, 503]) {
  test(`saved detail response ${status} respects earlier draft boundaries`, async ({ page }) => {
    await page.addInitScript((plan) => sessionStorage.setItem("smart-itinerary.planning.v1", JSON.stringify({
      key: "3fa85f64-5717-4562-b3fc-2c963f66afa2", startedAt: Date.now(), result: plan,
    })), mockPlanDraftPartialImages);
    await page.route("**/api/bff/itineraries/saved/*", (route) => route.fulfill({ status, json: {} }));
    await page.goto(savedRoute);
    const title = status === 403 ? "This itinerary is private" : status === 404 ? "Saved itinerary not found" : "Could not open the saved itinerary";
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
    await expect(page.getByRole("heading", { name: mockSavedTrip.trip_title })).toHaveCount(0);
    if (status === 503) {
      await page.getByRole("button", { name: "View earlier draft without photographs" }).click();
      await expect(page.getByText("Earlier planning draft")).toBeVisible();
      await expect(page.getByTestId("neutral-hero")).toBeVisible();
    } else {
      await expect(page.getByRole("button", { name: /View earlier draft/ })).toHaveCount(0);
    }
  });
}

for (const width of [360, 390, 768, 1280, 1440, 1920]) {
  test(`sample journal fits ${width}px with functional tabs`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setViewportSize({ width, height: 900 });
    if (width === 390) await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/itineraries/sample");
    await expect(page.getByText("Illustrative Sample Itinerary")).toBeVisible();
    await expect(page.getByText("Date undecided", { exact: true })).toHaveCount(2);
    await expect(page.getByText("Saved to My Trips")).toHaveCount(0);
    async function fit(name: string) {
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      if ([390, 1440].includes(width)) {
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.screenshot({ path: `${folder}/${name}-${width}.png`, fullPage: true, animations: "disabled" });
      }
    }
    await expect(page.locator(".journal-hero img")).toHaveAttribute("src", "/images/landing/fushimi-inari-torii.webp");
    await fit("overview");
    if (width === 1440) {
      await page.locator(".journal-hero").screenshot({ path: `${folder}/hero-1440.png`, animations: "disabled" });
      await page.getByRole("button", { name: "Kiyomizu-dera", exact: true }).click();
      await expect(page.getByTestId("hero-photo-caption")).toContainText("Kiyomizu-dera");
      await expect(page.locator(".journal-hero img").last()).toHaveAttribute("src", "/images/landing/kyoto-kiyomizu-autumn.webp");
    }
    const overview = page.getByRole("tab", { name: "Overview" });
    await overview.focus();
    await overview.press("ArrowRight");
    await expect(page.getByRole("tab", { name: "Day by Day" })).toHaveAttribute("aria-selected", "true");
    await page.getByRole("button", { name: /Day 02/ }).click();
    await expect(page.locator('[data-activity-type="meal"]')).toBeVisible();
    await expect(page.locator('[data-activity-type="rest"]')).toBeVisible();
    if (width >= 1280) await expect(page.getByRole("navigation", { name: "Itinerary days" })).toHaveCSS("position", "sticky");
    await fit("timeline");
    await selectTab(page, "Attractions & Photos");
    await fit("photos");
    if (width === 1440) {
      await page.getByRole("button", { name: /View Fushimi Inari Taisha/ }).click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await page.screenshot({ path: `${folder}/lightbox-1440.png`, animations: "disabled" });
      await page.keyboard.press("Escape");
    }
    await selectTab(page, "Travel & Stay");
    await fit("travel-stay");
    if ([390, 1440].includes(width)) expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
    expect(errors).toEqual([]);
  });
}
