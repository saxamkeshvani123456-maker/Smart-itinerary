import { expect, test, type Page } from "@playwright/test";
import { mockValidationError422, mockValidationSuccess } from "../../src/lib/fixtures/travel-validation";
import { mockPlanDraftPartialImages } from "../../src/lib/fixtures/plan-outcomes";

const validationPath = "**/api/bff/travel-requirements/validate";
const shots = "test-results/f16";
test.beforeEach(async ({ page }) => {
  await page.route("https://upload.wikimedia.org/**", (route) => route.abort());
});
async function details(page: Page) {
  await page.goto("/plan");
  await page.getByLabel("Starting location (required)").fill("Kyoto, Japan");
  await page.getByLabel("Destinations (required)").fill("Nara, Japan");
  await page.getByLabel("Destinations (required)").press("Enter");
}
async function preferences(page: Page) {
  await page.getByRole("button", { name: "Continue to Preferences" }).click();
  await expect(page).toHaveURL(/\/plan\/preferences$/);
}
async function review(page: Page) {
  await page.getByRole("button", { name: "Review Your Journey" }).click();
  await expect(page).toHaveURL(/\/plan\/review$/);
}

test("guards direct entry, validates compulsory inputs and recovers an ordered draft", async ({ page }) => {
  await page.goto("/plan/review");
  await expect(page).toHaveURL(/\/plan$/);
  await page.getByRole("button", { name: "Continue to Preferences" }).click();
  await expect(page.getByText("Enter a starting location of 1 to 200 characters.")).toBeVisible();
  await page.screenshot({ path: `${shots}/validation-errors.png`, fullPage: true, animations: "disabled" });
  await details(page);
  const input = page.getByLabel("Destinations (required)");
  await input.evaluate((element) => {
    const data = new DataTransfer();
    data.setData("text/plain", "Kyoto, Japan\nUji, Japan");
    element.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  });
  await page.getByRole("button", { name: "Move Uji, Japan earlier" }).press("Enter");
  await expect(page.getByRole("list", { name: "Requested destinations" }).getByRole("listitem")).toHaveText([/1. Nara/, /2. Uji/, /3. Kyoto/]);
  await page.getByRole("button", { name: "Remove Uji, Japan" }).click();
  const count = page.getByRole("spinbutton", { name: "Traveller count (required)" });
  await count.fill("101");
  await page.getByRole("button", { name: "Continue to Preferences" }).click();
  await expect(page.getByText("Enter a whole number from 1 to 100.")).toBeVisible();
  await count.fill("2");
  await count.press("ArrowUp");
  await expect(count).toHaveValue("3");
  await page.getByLabel("Start date").fill("2027-04-10");
  await page.getByLabel("End date").fill("2027-04-25");
  await page.getByRole("button", { name: "Continue to Preferences" }).click();
  await expect(page.getByText("The date range must span at most 14 calendar days.")).toBeVisible();
  await page.getByLabel("End date").fill("2027-04-12");
  await expect(page.getByText("3 calendar days from your dates", { exact: false })).toBeVisible();
  await page.getByRole("radio", { name: "One way" }).check();
  await page.reload();
  await expect(count).toHaveValue("3");
  await expect(page.getByRole("radio", { name: "One way" })).toBeChecked();
  await preferences(page);
  await page.getByRole("link", { name: "Back to Trip Details" }).click();
  await expect(page.getByRole("list", { name: "Requested destinations" }).getByRole("listitem")).toHaveCount(2);
  await page.getByRole("button", { name: "Start over" }).click();
  await page.getByRole("button", { name: "Keep editing" }).click();
  await expect(input).toBeVisible();
  await page.getByRole("button", { name: "Start over" }).click();
  await page.getByRole("button", { name: "Clear draft" }).click();
  await expect(page.getByLabel("Starting location (required)")).toHaveValue("");
});

test("reviews backend provenance, edits and hands off to a single unified planning request", async ({ page }) => {
  const requests: Record<string, unknown>[] = [];
  const providerCalls: string[] = [];
  const planningCalls: Record<string, unknown>[] = [];
  await page.route("**/api/bff/itineraries/plan", async (route) => {
    planningCalls.push(route.request().postDataJSON());
    await route.fulfill({ json: { ...mockPlanDraftPartialImages, itinerary_id: null } });
  });
  page.on("request", (request) => {
    if (/\/itineraries\/(generate|images)|wikimedia|generativelanguage/.test(request.url()) && request.resourceType() !== "image")
      providerCalls.push(request.url());
  });
  await page.route(validationPath, async (route) => {
    const payload = route.request().postDataJSON();
    requests.push(payload);
    expect(route.request().headers()["x-requested-with"]).toBe("SmartItinerary");
    await route.fulfill({ json: {
      ...mockValidationSuccess,
      normalized_requirements: { ...mockValidationSuccess.normalized_requirements, accommodation: payload.accommodation ?? "auto",
        special_instructions: payload.special_instructions ?? null, avoid_preferences: payload.avoid_preferences ?? [] },
      applied_defaults: { trip_type: "round_trip", ending_location: "Kyoto, Japan" },
    } });
  });
  await details(page);
  await preferences(page);
  await expect(page.getByRole("button", { name: /Decide automatically/ })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: /Luxury/ }).click();
  await page.getByRole("button", { name: "Early starts" }).click();
  await page.getByLabel("Special instructions").fill("Please allow time for quiet mornings.");
  await page.reload();
  await expect(page.getByRole("button", { name: /Luxury/ })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("slider")).toHaveCount(0);
  await review(page);
  await expect(page.getByText("Removed duplicate destination entries", { exact: false })).toBeVisible();
  await expect(page.getByText("Derived", { exact: true })).toBeVisible();
  await expect(page.getByText("Default", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Generate My Itinerary" })).toBeEnabled();
  await expect(page.getByText(/Images per attraction/i)).toHaveCount(0);
  await page.getByRole("link", { name: "Edit preferences" }).click();
  await page.getByLabel("Special instructions").fill("Allow a free afternoon.");
  await review(page);
  await expect(page.getByText("Allow a free afternoon.")).toBeVisible();
  await page.getByRole("button", { name: "Generate My Itinerary" }).click();
  await expect(page).toHaveURL(/\/itineraries\/current$/);
  await expect(page.getByRole("heading", { name: mockPlanDraftPartialImages.itinerary.trip_title })).toBeVisible();
  expect(requests).toHaveLength(2);
  expect(requests[0]).toMatchObject({ accommodation: "luxury", avoid_preferences: ["Early starts"] });
  for (const request of requests) expect(request).not.toHaveProperty("images_per_site");
  expect(planningCalls).toHaveLength(1);
  expect(planningCalls[0]).toMatchObject({ images_per_site: 8, special_instructions: "Allow a free afternoon." });
  expect(providerCalls).toEqual([]);
});

test("retains input on a failed validation and maps indexed issues back to details", async ({ page }) => {
  let attempts = 0;
  await page.route(validationPath, (route) => {
    attempts++;
    return attempts === 1 ? route.fulfill({ status: 503, json: {}, headers: { "x-request-id": "test-request-id" } }) :
      route.fulfill({ status: 422, json: mockValidationError422 });
  });
  await details(page);
  await page.getByLabel("Destinations (required)").fill("Uji, Japan");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await preferences(page);
  await review(page);
  await expect(page.getByText(/test-request-id/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Generate My Itinerary" })).toBeDisabled();
  await page.getByRole("button", { name: "Try validation again" }).click();
  await page.getByRole("link", { name: /Requested destinations \(2\)/ }).click();
  await expect(page.getByText("Enter non-empty text.")).toBeVisible();
  await expect(page.getByLabel("Starting location (required)")).toHaveValue("Kyoto, Japan");
});

test("a delayed validation cannot overwrite a newer review", async ({ page }) => {
  let releaseOldResponse!: () => void;
  const delayed = new Promise<void>((resolve) => { releaseOldResponse = resolve; });
  await page.route(validationPath, async (route) => {
    const notes = route.request().postDataJSON().special_instructions as string | undefined;
    if (!notes) await delayed;
    await route.fulfill({ json: {
      ...mockValidationSuccess,
      normalized_requirements: {
        ...mockValidationSuccess.normalized_requirements,
        special_instructions: notes ?? "Obsolete response",
      },
    } }).catch(() => undefined);
  });
  try {
    await details(page);
    await preferences(page);
    const first = page.waitForRequest(validationPath);
    await review(page);
    await first;
    await expect(page.getByRole("button", { name: "Generate My Itinerary" })).toBeDisabled();
    await page.getByRole("link", { name: "Back to Preferences" }).click();
    await page.getByLabel("Special instructions").fill("Latest requirements");
    await review(page);
    await expect(page.getByText("Latest requirements", { exact: true })).toBeVisible();
    releaseOldResponse();
    await expect(page.getByText("Obsolete response", { exact: true })).toHaveCount(0);
  } finally {
    releaseOldResponse();
  }
});

for (const width of [360, 390, 768, 1280, 1440, 1920]) {
  test(`planner fits ${width}px with no unexpected errors`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
    await page.setViewportSize({ width, height: 900 });
    if (width === 390) await page.emulateMedia({ reducedMotion: "reduce" });
    await page.route(validationPath, (route) => route.fulfill({ json: mockValidationSuccess }));
    async function inspect(name: string) {
      await expect(page.locator("main h1")).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      if ([390, 1440].includes(width)) {
        await expect.poll(() => page.locator("[data-gsap-stagger]").evaluateAll((nodes) =>
          nodes.every((node) => getComputedStyle(node).opacity === "1"),
        )).toBe(true);
        await page.screenshot({
          path: `${shots}/${name}-${width}${width === 390 ? "-reduced-motion" : ""}.png`,
          fullPage: true, animations: "disabled",
        });
      }
    }
    await details(page);
    await inspect("details-populated");
    await preferences(page);
    await page.getByRole("button", { name: /Hostel/ }).click();
    await inspect("preferences-selected");
    await review(page);
    await expect(page.getByRole("button", { name: "Generate My Itinerary" })).toBeEnabled();
    await inspect("review-normalized");
    expect(errors).toEqual([]);
  });
}
