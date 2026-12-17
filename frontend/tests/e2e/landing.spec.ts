import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const SCREENSHOT_DIR =
  "C:\\Users\\HP\\.gemini\\antigravity\\brain\\65ccc9a9-14da-455c-a31e-d33cbd26f170\\scratch\\screenshots";

const LANDING_VIEWPORTS = [
  { name: "mobile-360", width: 360, height: 800 },
  { name: "mobile-390", width: 390, height: 844 },
  { name: "tablet-768", width: 768, height: 1024 },
  { name: "laptop-1280", width: 1280, height: 800 },
  { name: "desktop-1440", width: 1440, height: 900 },
  { name: "desktop-1920", width: 1920, height: 1080 },
] as const;

test.describe("Phase F1.5 Cinematic Landing Page & Navigation Shell", () => {
  for (const vp of LANDING_VIEWPORTS) {
    test(`verifies responsive layout, images, fonts, a11y, and zero AI/image calls at ${vp.width}px`, async ({
      page,
    }) => {
      const consoleErrors: string[] = [];
      const pageErrors: string[] = [];
      const failedResponses: string[] = [];
      const backendCalls: string[] = [];

      page.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(msg.text());
      });
      page.on("pageerror", (err) => pageErrors.push(err.message));
      page.on("request", (req) => {
        const url = req.url();
        if (
          url.includes("/api/bff/itineraries/plan") ||
          url.includes("/api/bff/itineraries/generate") ||
          url.includes("/api/bff/itineraries/images") ||
          url.includes("generativelanguage.googleapis.com") ||
          url.includes("commons.wikimedia.org")
        ) {
          backendCalls.push(url);
        }
      });
      page.on("response", (res) => {
        if (res.status() >= 400) {
          failedResponses.push(`${res.status()} ${res.url()}`);
        }
      });

      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto("/", { waitUntil: "networkidle" });
      await page.evaluate(async () => {
        await document.fonts.ready;
      });
      await page.waitForTimeout(750);

      // Verify hero photograph loaded and zero AI/Wikimedia runtime calls fired
      expect(backendCalls).toEqual([]);
      const heroImgStatus = await page.evaluate(() => {
        const img = document.querySelector("section img");
        return img instanceof HTMLImageElement
          ? { complete: img.complete, naturalWidth: img.naturalWidth }
          : null;
      });
      expect(heroImgStatus).not.toBeNull();
      expect(heroImgStatus!.complete).toBe(true);
      expect(heroImgStatus!.naturalWidth).toBeGreaterThan(0);

      // Verify Warm Ivory / Playfair / Inter tokens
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

      fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
      if (vp.width === 1280) {
        await page.screenshot({
          path: path.join(SCREENSHOT_DIR, "landing-hero-1280.png"),
          fullPage: false,
        });
      }

      // Scroll smoothly down so below-the-fold lazy images load & ScrollTrigger reveals settle
      await page.evaluate(async () => {
        const step = Math.max(400, Math.floor(window.innerHeight * 0.8));
        for (let y = 0; y <= document.body.scrollHeight; y += step) {
          window.scrollTo(0, y);
          await new Promise((r) => setTimeout(r, 120));
        }
        window.scrollTo(0, document.body.scrollHeight);
      });
      await page.waitForLoadState("networkidle");
      await page.waitForTimeout(500);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(250);

      // Verify all images loaded without broken URLs
      const brokenImgs = await page.evaluate(() =>
        Array.from(document.querySelectorAll("img"))
          .filter((img) => !img.complete || img.naturalWidth === 0)
          .map((img) => img.getAttribute("src")),
      );
      expect(brokenImgs).toEqual([]);

      // Verify zero horizontal overflow
      const overflow = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
      }));
      expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth);

      // Verify touch targets >= 44px on primary hero interactive buttons
      const heroButtonsOk = await page.evaluate(() => {
        const targets = Array.from(
          document.querySelectorAll("section a, section button"),
        ).filter((el) => {
          const rect = el.getBoundingClientRect();
          return rect.width > 0 && rect.height > 0;
        });
        return targets.every((el) => el.getBoundingClientRect().height >= 44);
      });
      expect(heroButtonsOk).toBe(true);

      // Audit settled colors after the scroll-triggered reveals finish.
      await expect.poll(() => page.evaluate(() =>
        Array.from(document.querySelectorAll("main section")).every((section) =>
          getComputedStyle(section).opacity === "1",
        ),
      )).toBe(true);
      // Verify zero WCAG violations via axe-core
      const axeResults = await new AxeBuilder({ page }).analyze();
      expect(axeResults.violations).toEqual([]);

      if (vp.width === 1280) {
        const perf = await page.evaluate(() => {
          const nav = performance.getEntriesByType(
            "navigation",
          )[0] as PerformanceNavigationTiming | undefined;
          const paints = performance.getEntriesByType("paint");
          const fcp = paints.find((p) => p.name === "first-contentful-paint");
          return {
            domContentLoadedMs: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
            loadEventMs: nav ? Math.round(nav.loadEventEnd) : null,
            fcpMs: fcp ? Math.round(fcp.startTime) : null,
          };
        });
        fs.writeFileSync(
          path.join(SCREENSHOT_DIR, "landing-perf-1280.json"),
          JSON.stringify(perf, null, 2),
        );
        await page.screenshot({
          path: path.join(SCREENSHOT_DIR, "landing-full-1280.png"),
          fullPage: true,
        });
      } else {
        await page.screenshot({
          path: path.join(SCREENSHOT_DIR, `landing-${vp.name}.png`),
          fullPage: true,
        });
      }

      expect(failedResponses).toEqual([]);
      expect(consoleErrors).toEqual([]);
      expect(pageErrors).toEqual([]);
    });
  }

  test("verifies hero carousel switching, pause toggle, CTA navigation, and mobile drawer", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/", { waitUntil: "networkidle" });

    await expect(page.locator("#hero-dest-name")).toHaveText("Amber Fort, Jaipur");
    await page.getByRole("button", { name: "Udaipur" }).click();
    await expect(page.locator("#hero-dest-name")).toHaveText("Udaipur, Rajasthan");
    await page.waitForTimeout(550);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "landing-hero-udaipur.png"),
      fullPage: false,
    });

    // Pause motion control
    const pauseBtn = page.getByRole("button", {
      name: "Pause background destination motion",
    });
    await pauseBtn.click();
    await expect(
      page.getByRole("button", { name: "Resume background destination motion" }),
    ).toHaveAttribute("aria-pressed", "true");

    // Photography credits dialog
    await page.getByRole("button", { name: "Photography Credits" }).click();
    await expect(
      page.getByRole("dialog", { name: "Photography Licences & Attribution" }),
    ).toBeVisible();
    await page.keyboard.press("Escape");

    // Primary CTA opens the planner and back home
    await page
      .getByRole("link", { name: "Plan Your Journey" })
      .first()
      .click();
    await expect(page).toHaveURL(/\/plan$/);
    await expect(page.getByRole("heading", { name: "Let’s plan your journey." })).toBeVisible();

    await page.route("**/api/bff/itineraries/saved?*", (route) => route.fulfill({ json: { items: [], next_offset: null } }));
    await page
      .getByRole("navigation", { name: "Primary" })
      .getByRole("link", { name: "My Trips", exact: true })
      .click();
    await expect(page).toHaveURL(/\/trips$/);
    await expect(page.getByRole("heading", { name: "My Trips", exact: true })).toBeVisible();

    await page
      .getByRole("navigation", { name: "Primary" })
      .getByRole("link", { name: "Home", exact: true })
      .click();
    await expect(page).toHaveURL(/\/$/);

    // Sample journal CTA -> /itineraries/sample
    await page.getByRole("link", { name: "Inspect Sample Journal" }).click();
    await expect(page).toHaveURL(/\/itineraries\/sample$/);
    await expect(page.getByText("Illustrative Sample Itinerary", { exact: true })).toBeVisible();

    // Mobile drawer navigation at 390px
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/", { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "Open navigation menu" }).click();
    const drawer = page.getByRole("dialog", { name: "Smart Itinerary" });
    await expect(drawer).toBeVisible();
    await page.waitForTimeout(350);
    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "landing-mobile-drawer.png"),
      fullPage: false,
    });
    await page.keyboard.press("Escape");
    await expect(drawer).toHaveCount(0);
  });

  test("recovers gracefully from hero image failure and honors reduced motion", async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.route("**/images/landing/amber-fort-dawn.webp", (route) =>
      route.abort(),
    );
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/", { waitUntil: "networkidle" });

    // Primary hero heading and CTAs stay intact with editorial fallback
    await expect(
      page.getByRole("heading", { level: 1, name: "Plan. Travel. Explore." }),
    ).toBeVisible();
    await expect(
      page.getByRole("link", { name: "Plan Your Journey" }).first(),
    ).toBeVisible();
    await expect(
      page.getByRole("img", { name: /Amber Fort in Jaipur/i }),
    ).toBeVisible();

    await page.screenshot({
      path: path.join(SCREENSHOT_DIR, "landing-reduced-motion.png"),
      fullPage: false,
    });
  });
});
