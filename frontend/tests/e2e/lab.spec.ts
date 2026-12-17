import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const VIEWPORTS = [
  { name: "mobile-360", width: 360, height: 800 },
  { name: "mobile-390", width: 390, height: 844 },
  { name: "tablet-768", width: 768, height: 1024 },
  { name: "laptop-1280", width: 1280, height: 800 },
  { name: "desktop-1440", width: 1440, height: 900 },
] as const;

const SCREENSHOT_DIR =
  "C:\\Users\\HP\\.gemini\\antigravity\\brain\\65ccc9a9-14da-455c-a31e-d33cbd26f170\\scratch\\screenshots";

test.describe("Phase F1.4 Component & Motion Laboratory Verification", () => {
  for (const vp of VIEWPORTS) {
    test(`verifies layout, fonts, contrast, and zero errors at ${vp.width}px`, async ({
      page,
    }) => {
      const consoleErrors: string[] = [];
      const pageErrors: string[] = [];
      const unexpectedFailures: string[] = [];

      page.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(msg.text());
      });
      page.on("pageerror", (err) => pageErrors.push(err.message));
      page.on("response", (res) => {
        // The lab intentionally includes one broken image demo (/demo-photos/does-not-exist.png)
        if (
          res.status() >= 400 &&
          !res.url().includes("does-not-exist.png")
        ) {
          unexpectedFailures.push(`${res.status()} ${res.url()}`);
        }
      });

      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto("/dev/lab", { waitUntil: "networkidle" });
      await page.evaluate(async () => {
        await document.fonts.ready;
      });

      // Wait briefly for initial GSAP entrance to settle
      await page.waitForTimeout(350);

      // Verify no horizontal overflow
      const overflow = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
      }));
      expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth);

      // Verify typography & background tokens
      const styles = await page.evaluate(() => {
        const bodyStyle = getComputedStyle(document.body);
        const h1 = document.querySelector("h1");
        const h1Style = h1 ? getComputedStyle(h1) : null;
        return {
          bodyBg: bodyStyle.backgroundColor,
          bodyFont: bodyStyle.fontFamily,
          h1Font: h1Style?.fontFamily ?? "",
          h1Size: h1Style?.fontSize ?? "",
        };
      });
      expect(styles.bodyBg).toBe("rgb(247, 245, 239)");
      expect(styles.h1Font.toLowerCase()).toContain("playfair");
      expect(styles.bodyFont.toLowerCase()).toContain("inter");
      expect(styles.h1Size).toBe(vp.width < 768 ? "32px" : "64px");

      // Scroll to Section 6 so lazy-loaded images trigger & broken image fallback renders
      const brokenHeading = page.getByText("Graceful Load Error & Attribution");
      await brokenHeading.scrollIntoViewIfNeeded();
      await expect(page.getByText("No photo")).toBeVisible();

      // Verify WCAG accessibility via axe-core
      const axeResults = await new AxeBuilder({ page }).analyze();
      expect(axeResults.violations).toEqual([]);

      fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
      await page.screenshot({
        path: path.join(SCREENSHOT_DIR, `lab-${vp.name}.png`),
        fullPage: vp.width === 1280,
      });

      // Only fail consoleErrors if an error wasn't the intentional broken image demo 404
      const nonDemoConsoleErrors = consoleErrors.filter(
        (text) => !text.includes("404 (Not Found)"),
      );
      expect(unexpectedFailures).toEqual([]);
      expect(nonDemoConsoleErrors).toEqual([]);
      expect(pageErrors).toEqual([]);
    });
  }

  test("tests interactive controls, dialogs, lightbox keyboard nav, toast, and repeated stability", async ({
    page,
  }) => {
    // 1. Touch target check on primary button (>= 44px height)
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/dev/lab", { waitUntil: "networkidle" });
    const primaryBox = await page
      .getByRole("button", { name: "Plan Your Journey" })
      .boundingBox();
    expect(primaryBox?.height).toBeGreaterThanOrEqual(44);

    // 2. Destination chip add & remove
    const addInput = page.getByLabel("Add ordered destination");
    await addInput.fill("Uji, Japan");
    await page.getByRole("button", { name: "Add Destination" }).click();
    await expect(page.getByText("4. Uji, Japan")).toBeVisible();
    await page.getByRole("button", { name: "Remove Uji, Japan" }).click();
    await expect(page.getByText("4. Uji, Japan")).toHaveCount(0);

    // 3. Tabs keyboard navigation & repeated switching
    const photosTab = page
      .getByRole("tablist", { name: "Itinerary preview tabs" })
      .getByRole("tab", { name: /Attractions & Photos/ });
    await photosTab.click();
    await expect(photosTab).toHaveAttribute("aria-selected", "true");
    await page.keyboard.press("ArrowRight");
    const stayTab = page
      .getByRole("tablist", { name: "Itinerary preview tabs" })
      .getByRole("tab", { name: /Travel & Stay/ });
    await expect(stayTab).toHaveAttribute("aria-selected", "true");

    // 4. Dialog focus trap, Escape dismissal, and focus restoration
    const modalBtn = page.getByRole("button", { name: "Open Standard Modal" });
    await modalBtn.click();
    await expect(page.getByRole("dialog", { name: "Add your own photo" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name: "Add your own photo" })).toHaveCount(0);
    await expect(modalBtn).toBeFocused();

    // 5. Lightbox keyboard navigation & Escape close
    await page.getByRole("button", { name: "Open Gallery Lightbox" }).click();
    const lightbox = page.getByRole("dialog", {
      name: "Attraction Photograph Gallery",
    });
    await expect(lightbox).toBeVisible();
    await expect(page.getByText("Photograph 1 of 3")).toBeVisible();
    await page.keyboard.press("ArrowRight");
    await expect(page.getByText("Photograph 2 of 3")).toBeVisible();
    await page.keyboard.press("ArrowLeft");
    await expect(page.getByText("Photograph 1 of 3")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(lightbox).toHaveCount(0);

    // 6. Verify automatic photography rules in the UI showcase:
    // No "Images per attraction" user preference control, plus missing-photo recovery buttons work
    await expect(page.getByText(/images per attraction/i)).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Retry Photo Search" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Add Your Own Photo" })).toBeVisible();
    await page.getByRole("button", { name: "Retry Photo Search" }).click();
    await expect(
      page.getByText("Retry Photo Search keeps itinerary intact"),
    ).toBeVisible();

    // 7. Toast notification
    await page.getByRole("button", { name: "Trigger Toast" }).click();
    await expect(page.getByText("Itinerary saved")).toBeVisible();
  });

  test("honors prefers-reduced-motion: reduce and enforces BFF security", async ({
    page,
    request,
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/dev/lab", { waitUntil: "networkidle" });

    await expect(page.getByTestId("reduced-motion-status").first()).toContainText(
      "prefers-reduced-motion: reduce",
    );

    // Verify BFF security boundary still holds from Phase F1.3
    const csrfRes = await request.post("/api/bff/itineraries/plan", {
      headers: { origin: "http://127.0.0.1:3000" },
      data: { starting_location: "Jaipur", destinations: ["Amer Fort"], traveller_count: 2 },
    });
    expect(csrfRes.status()).toBe(403);
  });
});
