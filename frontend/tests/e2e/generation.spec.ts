import { expect, test, type Page, type Route } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mockValidationError422, mockValidationSuccess } from "../../src/lib/fixtures/travel-validation";
import { mockPlanClarificationRequired, mockPlanDraftPartialImages, mockPlanInfeasible, mockPlanPersistenceFailed } from "../../src/lib/fixtures/plan-outcomes";
import { mockSavedPage, mockSavedTrip } from "../../src/lib/fixtures/saved-trips";

const plan = "**/api/bff/itineraries/plan";
const shots = "test-results/f17";

test.beforeEach(async ({ page }) => {
  await page.route("https://upload.wikimedia.org/**", (route) => route.abort());
});

async function review(page: Page) {
  await page.route("**/api/bff/travel-requirements/validate", (route) => route.fulfill({ json: mockValidationSuccess }));
  await page.goto("/plan");
  await page.getByLabel("Starting location (required)").fill("Kyoto, Japan");
  await page.getByLabel("Destinations (required)").fill("Nara, Japan");
  await page.getByLabel("Destinations (required)").press("Enter");
  await page.getByRole("button", { name: "Continue to Preferences" }).click();
  await page.getByRole("button", { name: "Review Your Journey" }).click();
  await expect(page.getByRole("button", { name: "Generate My Itinerary" })).toBeEnabled();
}
async function submit(page: Page) {
  await page.getByRole("button", { name: "Generate My Itinerary" }).click();
}
function gate() {
  let release!: () => void;
  const wait = new Promise<void>((resolve) => { release = resolve; });
  return { wait, release };
}

test("one explicit submission survives remount and opens saved detail through BFF", async ({ page }) => {
  const pending = gate();
  let calls = 0;
  let detailCalls = 0;
  let headers: Record<string, string> = {};
  const payloads: unknown[] = [];
  await page.route(plan, async (route) => {
    calls++;
    headers = route.request().headers();
    payloads.push(route.request().postDataJSON());
    await pending.wait;
    await route.fulfill({ json: mockPlanDraftPartialImages });
  });
  await page.route("**/api/bff/itineraries/saved/*", async (route) => {
    detailCalls++;
    await route.fulfill({ json: mockSavedTrip });
  });
  try {
    await review(page);
    await page.getByRole("button", { name: "Generate My Itinerary" }).evaluate((button) => {
      (button as HTMLButtonElement).click();
      (button as HTMLButtonElement).click();
    });
    const loading = page.getByRole("progressbar", { name: "Generating itinerary" });
    await expect(loading).toBeVisible();
    await expect(loading).not.toHaveAttribute("aria-valuenow");
    await expect(page.getByText("Your planning request is in progress.")).toBeVisible();
    await page.getByRole("button", { name: "Return to Review" }).click();
    await expect(page.getByRole("alertdialog")).toContainText("may continue");
    await page.getByRole("alertdialog").getByRole("button", { name: "Return to Review" }).click();
    await expect(page).toHaveURL(/\/plan\/review$/);
    await page.getByRole("link", { name: "View Planning Status" }).click();
    await expect(loading).toBeVisible();
    expect(calls).toBe(1);
    expect(headers["idempotency-key"]).toMatch(/^[\da-f-]{36}$/);
    expect(headers["x-requested-with"]).toBe("SmartItinerary");
    expect(payloads).toEqual([{ starting_location: "Kyoto, Japan", destinations: ["Nara, Japan"], traveller_count: 1, images_per_site: 8 }]);
    pending.release();
    await expect(page).toHaveURL(new RegExp("/itineraries/" + mockSavedTrip.itinerary_id + "$"));
    await expect(page.getByRole("heading", { name: mockSavedTrip.draft.itinerary.trip_title })).toBeVisible();
    await expect(page.getByText("Saved to My Trips", { exact: true })).toBeVisible();
    expect(detailCalls).toBeGreaterThan(0);
  } finally { pending.release(); }
});

test("refresh preserves an uncertain attempt and retry explicitly reuses its key", async ({ page }) => {
  const pending = gate();
  const keys: string[] = [];
  await page.route(plan, async (route) => {
    keys.push(route.request().headers()["idempotency-key"]!);
    if (keys.length === 1) {
      await pending.wait;
      await route.abort().catch(() => undefined);
      return;
    }
    await route.fulfill({ status: 409, json: { error: { code: "idempotency_conflict" }, request_id: "conflict-ref" } });
  });
  try {
    await review(page);
    await submit(page);
    await expect(page.getByRole("progressbar")).toBeVisible();
    await expect.poll(() => keys.length).toBe(1);
    await page.reload();
    await expect(page.getByRole("heading", { name: "Your planning outcome is uncertain" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Check My Trips" })).toBeVisible();
    expect(keys).toHaveLength(1);
    await page.getByRole("button", { name: "Retry this submission" }).click();
    await page.getByRole("button", { name: "Retry request" }).click();
    await expect(page.getByText(/conflict-ref/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Retry this submission" })).toHaveCount(0);
    expect(keys).toEqual([keys[0], keys[0]]);
    await page.reload();
    await expect(page.getByText(/conflict-ref/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Retry this submission" })).toHaveCount(0);
  } finally { pending.release(); }
});

for (const outcome of [
  { fixture: mockPlanClarificationRequired, title: "A little more detail", note: mockPlanClarificationRequired.itinerary.clarification_questions[0] },
  { fixture: mockPlanInfeasible, title: "This journey needs an adjustment", note: mockPlanInfeasible.itinerary.infeasibility_reasons[0] },
]) {
  test(`shows actual ${outcome.fixture.outcome} reasons and allows a changed request`, async ({ page }) => {
    const keys: string[] = [];
    await page.route(plan, async (route) => {
      keys.push(route.request().headers()["idempotency-key"]!);
      await route.fulfill({ json: outcome.fixture });
    });
    await review(page);
    await submit(page);
    await expect(page.getByRole("heading", { name: outcome.title })).toBeVisible();
    await expect(page.getByText(outcome.note!, { exact: true })).toBeVisible();
    await page.getByRole("link", { name: "Edit travel preferences" }).click();
    await page.getByLabel("Special instructions").fill("Allow more time for local travel.");
    await page.getByRole("button", { name: "Review Your Journey" }).click();
    await submit(page);
    await expect(page.getByRole("heading", { name: outcome.title })).toBeVisible();
    expect(keys).toHaveLength(2);
    expect(keys[0]).not.toBe(keys[1]);
  });
}

test("recovers a persistence-failed usable draft without a second POST", async ({ page }) => {
  let calls = 0;
  await page.route(plan, (route) => {
    calls++;
    return route.fulfill({ status: 503, json: mockPlanPersistenceFailed });
  });
  await review(page);
  await submit(page);
  await expect(page.getByRole("heading", { name: "Your draft is ready" })).toBeVisible();
  await page.screenshot({ path: `${shots}/persistence-1280.png`, fullPage: true, animations: "disabled" });
  await page.getByRole("button", { name: "View usable itinerary" }).click();
  await expect(page).toHaveURL(/\/itineraries\/current$/);
  await page.reload();
  await expect(page.getByRole("heading", { name: mockPlanPersistenceFailed.itinerary.trip_title })).toBeVisible();
  await expect(page.getByText("Saving could not be confirmed", { exact: true })).toBeVisible();
  expect(calls).toBe(1);
});

test("timeout preserves request reference and can check recent trips without regenerating", async ({ page }) => {
  await page.route(plan, (route) => route.fulfill({ status: 504, json: { error: { code: "upstream_timeout" }, request_id: "timeout-ref" } }));
  await page.route("**/api/bff/itineraries/saved?limit=10", (route) => route.fulfill({ json: mockSavedPage }));
  await review(page);
  await submit(page);
  await expect(page.getByRole("heading", { name: "Your planning outcome is uncertain" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Copy request ID" })).toBeVisible();
  await expect(page.getByText("timeout-ref", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Check My Trips" }).click();
  await expect(page.getByRole("link", { name: mockSavedPage.items[0]!.trip_title })).toBeVisible();
});

for (const scenario of [
  { name: "disconnect", respond: (route: Route) => route.abort(), title: "Your planning outcome is uncertain" },
  { name: "malformed success", respond: (route: Route) => route.fulfill({ body: "not JSON" }), title: "Your planning outcome is uncertain" },
  { name: "invalid requirements", respond: (route: Route) => route.fulfill({ status: 422, json: mockValidationError422 }), title: "Your journey could not be planned" },
]) {
  test(`recovers from ${scenario.name}`, async ({ page }) => {
    await page.route(plan, scenario.respond);
    await review(page);
    await submit(page);
    await expect(page.getByRole("heading", { name: scenario.title })).toBeVisible();
    if (scenario.name === "invalid requirements") {
      await expect(page.getByText(/destinations\[1\]: Enter non-empty text/)).toBeVisible();
      await page.getByRole("link", { name: "Edit trip details" }).click();
      await expect(page.getByLabel("Starting location (required)")).toHaveValue("Kyoto, Japan");
    }
  });
}

test("surfaces AI consistency 502 diagnostics without blaming user input or leaking provider text", async ({ page }) => {
  await page.route(plan, (route) =>
    route.fulfill({
      status: 502,
      json: {
        error: { code: "itinerary_validation_failed", message: "INTERNAL_GEMINI_SECRET_TRACE" },
        request_id: "req-502-e2e",
        generation: {
          prompt_version: "itinerary-v1.5.1",
          model: "gemini-3.5-flash-lite",
          duration_ms: 9100,
          provider_attempt_count: 2,
          correction_count: 1,
        },
        validation: {
          issues: [
            {
              code: "activity_overlap",
              path: ["days", 0, "activities", 1],
              message: "RAW_ISSUE_MESSAGE_NOT_FOR_UI",
              schedule: {
                activity: { day_number: 1, activity_number: 2, start_time: "09:30", end_time: "10:30", end_day_number: 1, start_utc_offset_minutes: 300, end_utc_offset_minutes: 300, duration_minutes: 60 },
                conflicting_activity: { day_number: 1, activity_number: 1, start_time: "08:00", end_time: "10:00", end_day_number: 1, start_utc_offset_minutes: 300, end_utc_offset_minutes: 300, duration_minutes: 120 },
                overlap_minutes: 30,
              },
              area: "internal",
              severity: "error",
              auto_correctable: true,
            },
          ],
        },
      },
    }),
  );
  await review(page);
  await submit(page);
  await expect(page.getByRole("heading", { name: "Your journey could not be planned" })).toBeVisible();
  await expect(page.getByText(/Draft consistency check failed/)).toBeVisible();
  await expect(page.getByText(/Your travel requirements were accepted, but the AI planner/)).toBeVisible();
  await expect(page.getByText("req-502-e2e", { exact: true })).toBeVisible();
  await expect(page.locator("body")).not.toContainText("INTERNAL_GEMINI_SECRET_TRACE");
  await expect(page.locator("body")).not.toContainText("RAW_ISSUE_MESSAGE_NOT_FOR_UI");

  await expect(page.getByText("Technical details")).toBeVisible();
  await expect(page.getByText("gemini-3.5-flash-lite")).toBeVisible();
  await expect(page.getByText(/activity_overlap \(days\[0\]\.activities\[1\]\)/)).toBeVisible();
  await expect(page.getByText("Overlap: 30 minutes")).toBeVisible();
  await expect(page.getByText(/Day 1, activity 2: 09:30.*10:30/)).toBeVisible();
  await expect(page.getByText(/Day 1, activity 1: 08:00.*10:00/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry this submission" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Check My Trips" })).toBeVisible();
});

test("debug button displays the rejected overlapping schedule and actual prompt response", async ({ page }) => {
  let debugCalls = 0;
  await page.route(plan, (route) => route.fulfill({ status: 503, json: { error: { code: "ai_unavailable" }, request_id: "original-503" } }));
  await page.route("**/api/bff/itineraries/debug", (route) => {
    debugCalls++;
    return route.fulfill({ json: {
      debug_only: true, provider_attempt_count: 1, system_instruction: "Exact system prompt", user_input: "Exact trip data", raw_response: '{"debug":"raw overlapping output"}',
      draft: { days: [{ day_number: 2, title: "Arrival", starting_location: "Tokyo", ending_location: "Almaty", activities: [{ name: "Overlapping transfer", estimated_start_time: "05:30", estimated_end_time: "07:00", estimated_duration_minutes: 90, location: "Almaty" }] }] },
      validation: { issues: [{ code: "activity_overlap", path: ["days", 1, "activities", 0], message: "The timed activity overlaps an earlier activity.", schedule: { overlap_minutes: 30 } }] },
    } });
  });
  await review(page);
  await submit(page);
  await expect(page.getByRole("heading", { name: "Your journey could not be planned" })).toBeVisible();
  expect(debugCalls).toBe(0);
  await page.getByRole("button", { name: "Run debug & view prompt / response" }).click();
  await expect(page.getByText("Draft schedule (uncorrected)")).toBeVisible();
  await expect(page.getByText("Overlapping transfer")).toBeVisible();
  await expect(page.getByText(/05:30.*07:00/)).toBeVisible();
  await page.getByText("System prompt sent to Gemini").click();
  await expect(page.getByText("Exact system prompt")).toBeVisible();
  await page.getByText("Raw AI response", { exact: true }).click();
  await expect(page.getByText(/raw overlapping output/)).toBeVisible();
  await expect(page.getByText(/activity_overlap/)).toBeVisible();
  expect(debugCalls).toBe(1);
});

test("direct generation entry makes no planning request", async ({ page }) => {
  let calls = 0;
  await page.route(plan, (route) => { calls++; return route.abort(); });
  await page.goto("/plan/generating");
  await expect(page.getByRole("heading", { name: "Review your trip before planning" })).toBeVisible();
  expect(calls).toBe(0);
});

for (const width of [360, 390, 768, 1280, 1440, 1920]) {
  test(`compass and recovery fit ${width}px`, async ({ page }) => {
    const pending = gate();
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.setViewportSize({ width, height: 850 });
    if (width === 390) await page.emulateMedia({ reducedMotion: "reduce" });
    await page.route(plan, async (route) => {
      await pending.wait;
      await route.fulfill({ json: mockPlanClarificationRequired });
    });
    try {
      await review(page);
      await submit(page);
      await expect(page.getByRole("progressbar")).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      await expect(page.locator("[data-compass-ring]").first()).toHaveAttribute("fill", "none");
      if (width === 390) {
        await expect(page.locator(".journey-progress > span")).toHaveCSS("animation-name", "none");
      }
      if (width === 1440) {
        await page.evaluate(() => {
          Object.defineProperty(document, "hidden", { configurable: true, value: true });
          document.dispatchEvent(new Event("visibilitychange"));
        });
        await expect(page.locator(".journey-progress > span")).toHaveCSS("animation-play-state", "paused");
        await page.evaluate(() => {
          Object.defineProperty(document, "hidden", { configurable: true, value: false });
          document.dispatchEvent(new Event("visibilitychange"));
        });
      }
      if ([390, 1440].includes(width)) {
        await expect(page.locator("[data-compass-ring]").last()).toHaveCSS("opacity", "1");
        await page.screenshot({ path: `${shots}/generation-${width}.png`, fullPage: true, animations: "disabled" });
        expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
      }
      pending.release();
      await expect(page.getByRole("heading", { name: "A little more detail" })).toBeVisible();
      await expect(page.locator("[data-compass-needle]")).toHaveCount(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      if ([390, 1440].includes(width)) await page.screenshot({ path: `${shots}/clarification-${width}.png`, fullPage: true, animations: "disabled" });
      expect(errors).toEqual([]);
    } finally { pending.release(); }
  });
}
